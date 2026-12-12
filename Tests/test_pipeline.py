from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
import uuid

from CaptureService.android import AndroidConnectionManager, MockAndroidConnectionManager, AndroidDevice
from CaptureService.config import CaptureConfig, ROOT
from CaptureService.scrcpy import ScrcpyProcessManager
from CaptureService.service import SessionManager
import io
from unittest import mock

from CaptureService.sources import LatestFrame, SyntheticSource, MP4Source, StreamSource, VideoFrame
from CaptureService.telemetry import DjiMini4KAdapter, TelemetryProvider
from CaptureService.transport import CONNECTED, HEADER, MOCK_TELEMETRY, SIMULATED, VideoFrameTransport, qpc


def config(**kwargs):
    return CaptureConfig(width=160, height=90, reconnect_s=.1, mapping='AED.Test.'+uuid.uuid4().hex, **kwargs).validate()


def wait_for(predicate, timeout=5):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(.02)
    raise AssertionError('Timed out waiting for pipeline state')


class ConfigurationTests(unittest.TestCase):
    def test_defaults_and_roundtrip(self):
        c = CaptureConfig.load(ROOT/'Config/default.json')
        self.assertEqual((c.width, c.height, c.fps), (1280, 720, 30))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'config.json'
            c.save(path)
            self.assertEqual(c, CaptureConfig.load(path))

    def test_invalid_configuration(self):
        for changes in ({'fps': 0}, {'width': 99999}, {'height': -1}, {'drop_rate': float('nan')},
                        {'drop_rate': 2}, {'latency_ms': -1}, {'source': 'cloud'}, {'fps': True},
                        {'mapping': '../oops'}, {'source': 'mp4', 'mp4': 'missing.mp4'},
                        {'source': 'android', 'mock_telemetry': True}, {'mock_telemetry': 'false'},
                        {'decoder': 'unsupported'}, {'fly_package': 'x; reboot'},
                        {'source': 'stream'}, {'source': 'stream', 'url': 'file:///etc/passwd'},
                        {'source': 'stream', 'url': 'rtsp://user:pass@host/x'},
                        {'source': 'stream', 'url': 'rtsp://host/x', 'mock_telemetry': True},
                        {'latency_ms': 5000, 'width': 3840, 'height': 2160, 'fps': 120}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(CaptureConfig(), **changes).validate()

    def test_unknown_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'bad.json'
            path.write_text('{"secret_key": "oops"}')
            with self.assertRaises(ValueError):
                CaptureConfig.load(path)


class DeviceTests(unittest.TestCase):
    def manager(self, output):
        return AndroidConnectionManager(runner=lambda args: subprocess.CompletedProcess(args, 0, output, ''))

    def test_discovery(self):
        m = self.manager('List of devices attached\nUSB123 device product:x model:Pixel_7 transport_id:1\n192.168.0.2:5555 offline\nabc unauthorized\n* daemon started successfully *\n')
        devices = m.discover()
        self.assertEqual(len(devices), 3)
        self.assertEqual(devices[0].model, 'Pixel_7')
        self.assertEqual(m.select('USB123').serial, 'USB123')

    def test_loss_unauthorized_multiple(self):
        for output in ('', 'a unauthorized\n', 'a offline\n', 'a device\nb device\n'):
            with self.subTest(output=output), self.assertRaises(RuntimeError):
                self.manager(output).select()

    def test_wireless(self):
        self.assertIn('connected', self.manager('connected to 192.0.2.2:40000').connect('192.0.2.2:40000'))
        self.assertIn('Paired', self.manager('Successfully paired to x').pair('phone.local:40001', '123456'))
        for endpoint in ('-s', 'localhost', 'x:99999', 'x:1;echo'):
            with self.assertRaises(ValueError):
                AndroidConnectionManager.endpoint(endpoint)
        with self.assertRaises(RuntimeError):
            self.manager('failed to connect').connect('phone.local:5555')

    def test_fly_not_running_and_adb_failure(self):
        absent = AndroidConnectionManager(runner=lambda args: subprocess.CompletedProcess(args, 1, '', ''))
        self.assertFalse(absent.fly_running('USB123'))
        failed = AndroidConnectionManager(runner=lambda args: subprocess.CompletedProcess(args, 1, '', 'device offline'))
        with self.assertRaisesRegex(RuntimeError, 'offline'):
            failed.fly_running('USB123')

    def test_mock_disconnection_and_telemetry(self):
        mock = MockAndroidConnectionManager()
        adapter = DjiMini4KAdapter(mock)
        self.assertTrue(adapter.connect())
        self.assertNotIn('flight_control', adapter.capabilities)
        self.assertIsNone(adapter.get_telemetry().battery_pct)
        mock.connected = False
        self.assertFalse(adapter.is_connected())
        self.assertIsNone(TelemetryProvider().get_telemetry()['battery_pct'])
        self.assertTrue(TelemetryProvider(mock=True).get_telemetry()['simulated'])

    def test_scrcpy_feature_detection_and_view_only(self):
        manager = ScrcpyProcessManager(config())
        help_text = '--no-control --no-audio --video-buffer --window-borderless --video-codec'
        args = manager.command('USB123', help_text)
        self.assertIn('--no-control', args)
        self.assertNotIn('--hwdec=auto', args)
        self.assertIn('--hwdec=auto', manager.command('USB123', help_text+' --hwdec'))
        manager.config.decoder = 'software'
        with self.assertRaises(RuntimeError):
            manager.command('USB123', help_text)
        with self.assertRaises(RuntimeError):
            manager.command('USB123', '')


class SourceTests(unittest.TestCase):
    def test_capture_initialization_and_moving_frames(self):
        source = SyntheticSource(config())
        a, b = source.read(), source.read()
        self.assertEqual(len(a.pixels), a.width*a.height*4)
        self.assertNotEqual(a.pixels, b.pixels)
        self.assertGreaterEqual(b.captured, a.captured)
        source.close()
        with self.assertRaises(RuntimeError):
            source.read()

    def test_mailbox_drops_old_frames(self):
        slot = LatestFrame()
        slot.put('old')
        slot.put('latest')
        self.assertEqual(slot.read(), 'latest')
        self.assertIsNone(slot.read(.001))
        slot.close()
        with self.assertRaises(RuntimeError):
            slot.read()

    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg not installed')
    def test_mp4_decode_and_loop(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'clip.mp4'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
                'testsrc2=size=160x90:rate=30', '-t', '0.3', '-pix_fmt', 'yuv420p', str(path)], check=True,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            source = MP4Source(config(source='mp4', mp4=str(path)))
            try:
                a = wait_for(source.read)
                self.assertEqual(len(a.pixels), 160*90*4)
                time.sleep(.5)  # Beyond EOF: stream_loop must continue.
                b = wait_for(source.read)
                self.assertGreater(b.captured, a.captured)
            finally:
                source.close()
            self.assertFalse(source.thread.is_alive())


    def test_stream_source_low_latency_and_end_of_stream(self):
        class FakeProcess:
            def __init__(self, args, **kwargs):
                FakeProcess.args = args
                self.stdout = io.BytesIO(b'')   # upstream session ended immediately
            def poll(self):
                return 0
        c = config(source='stream', url='rtsp://127.0.0.1:8554/station')
        self.assertFalse(c.mock_telemetry)
        with mock.patch('CaptureService.sources.subprocess.Popen', FakeProcess):
            source = StreamSource(c)
            try:
                source.thread.join(2)
                with self.assertRaises(RuntimeError) as ended:
                    source.read(.2)
                self.assertIn('Network stream ended', str(ended.exception))
            finally:
                source.close()
        args = FakeProcess.args
        self.assertIn('nobuffer', args)
        self.assertEqual(args[args.index('-rtsp_transport')+1], 'tcp')
        self.assertEqual(args[args.index('-i')+1], 'rtsp://127.0.0.1:8554/station')
        self.assertNotIn('-stream_loop', args)   # live: never loop or replay


@unittest.skipUnless(os.name == 'nt', 'Windows named memory transport')
class TransportTests(unittest.TestCase):
    def test_contended_transport_skips_without_blocking(self):
        import threading
        c = config()
        entered, release = threading.Event(), threading.Event()
        with VideoFrameTransport(c.mapping, 160, 90, writer=True) as writer:
            with VideoFrameTransport(c.mapping, 160, 90) as reader:
                writer.publish(bytes(160*90*4), 160, 90, qpc())
                def hold():
                    with writer.lock(1000) as acquired:
                        assert acquired
                        entered.set()
                        release.wait(3)
                thread = threading.Thread(target=hold)
                thread.start()
                try:
                    self.assertTrue(entered.wait(1))
                    before = time.monotonic()
                    self.assertIsNone(reader.snapshot())
                    self.assertLess(time.monotonic()-before, .1)
                finally:
                    release.set()
                    thread.join(3)
                self.assertIsNotNone(reader.snapshot())

    def test_latest_frame_and_unavailable_telemetry(self):
        c = config()
        with VideoFrameTransport(c.mapping, c.width, c.height, writer=True) as writer:
            with VideoFrameTransport(c.mapping, c.width, c.height) as reader:
                for value in range(5):
                    pixels = bytes([value, 1, 2, 255])*c.width*c.height
                    self.assertTrue(writer.publish(pixels, c.width, c.height, qpc(), telemetry={'battery_pct': 100}))
                h, received = reader.snapshot()
                self.assertEqual(h[8], 5)
                self.assertEqual(received, pixels)
                self.assertTrue(__import__('math').isnan(h[12]))
                self.assertIsNone(reader.snapshot(h[8]))
                writer.invalidate()
                self.assertFalse(reader.snapshot()[0][7] & CONNECTED)
                with self.assertRaises(ValueError):
                    writer.publish(b'x', 160, 90, qpc())

    def test_single_producer_and_header_validation(self):
        c = config()
        with VideoFrameTransport(c.mapping, c.width, c.height, writer=True) as writer:
            with self.assertRaises(RuntimeError):
                VideoFrameTransport(c.mapping, c.width, c.height, writer=True)
            writer.publish(bytes(c.width*c.height*4), c.width, c.height, qpc())
            struct.pack_into('<I', writer.buffer, 24, 0xFFFFFFFF)
            with self.assertRaises(ValueError):
                writer.snapshot()

    def test_cross_process_frame(self):
        c = config()
        with VideoFrameTransport(c.mapping, c.width, c.height, writer=True) as writer:
            writer.publish(b'\x10\x20\x30\xff'*c.width*c.height, c.width, c.height, qpc())
            script = ('import sys; from CaptureService.transport import VideoFrameTransport; '
                      'r=VideoFrameTransport(sys.argv[1],160,90); h,p=r.snapshot(); '
                      'assert h[8]==1 and p[:4]==bytes([16,32,48,255]); r.close()')
            subprocess.run([__import__('sys').executable, '-c', script, c.mapping], check=True, cwd=ROOT)


@unittest.skipUnless(os.name == 'nt', 'Windows capture service')
class SessionTests(unittest.TestCase):
    def test_start_stop_restart(self):
        c = config()
        session = SessionManager(c)
        try:
            session.start()
            wait_for(lambda: session.capture.snapshot()['frames'] >= 3)
            with VideoFrameTransport(c.mapping, c.width, c.height) as reader:
                h, p = reader.snapshot()
                self.assertTrue(h[7] & SIMULATED)
                session.stop()
                self.assertFalse(reader.snapshot()[0][7] & CONNECTED)
                session.start()
                wait_for(lambda: session.capture.snapshot()['frames'] >= 2)
                self.assertTrue(reader.snapshot()[0][7] & CONNECTED)
        finally:
            session.stop()
        self.assertIsNone(session.capture.thread)

    def test_device_loss_and_reconnection(self):
        session = SessionManager(config())
        try:
            session.start()
            wait_for(lambda: session.capture.snapshot()['frames'] > 2)
            session.capture.mock_android.connected = False
            wait_for(lambda: session.capture.snapshot()['state'] == 'reconnecting')
            session.capture.mock_android.connected = True
            wait_for(lambda: session.capture.snapshot()['state'] == 'streaming')
        finally:
            session.stop()

    def test_android_loss_recovery_and_scrcpy_shutdown(self):
        class FakeAndroid:
            connected = True
            def select(self, serial=''):
                if not self.connected:
                    raise RuntimeError('Disconnected')
                return AndroidDevice('FAKE', 'device')
            def fly_running(self, *args): return True
        class FakeScrcpy:
            stopped = 0
            def alive(self): return True
            def stop(self): self.stopped += 1
        android, scrcpy = FakeAndroid(), FakeScrcpy()
        def source(c):
            android.select()
            return SyntheticSource(c)
        session = SessionManager(config(source='android'), source_factory=source, android=android, scrcpy=scrcpy)
        try:
            session.start()
            wait_for(lambda: session.capture.snapshot()['frames'] > 1)
            android.connected = False
            wait_for(lambda: session.capture.snapshot()['state'] == 'reconnecting')
            android.connected = True
            wait_for(lambda: session.capture.snapshot()['state'] == 'streaming')
        finally:
            session.stop()
        self.assertGreaterEqual(scrcpy.stopped, 2)

    def test_latency_drop_and_mock_labels(self):
        session = SessionManager(config(latency_ms=150, drop_rate=.5, mock_telemetry=True))
        try:
            session.start()
            wait_for(lambda: session.capture.snapshot()['frames'] >= 4)
            info = session.capture.snapshot()
            self.assertGreaterEqual(info['capture_to_publish_ms'], 140)
            self.assertGreater(info['dropped'], 0)
            with VideoFrameTransport(session.capture.config.mapping, 160, 90) as reader:
                self.assertTrue(reader.snapshot()[0][7] & MOCK_TELEMETRY)
        finally:
            session.stop()

    def test_stale_source_is_marked(self):
        class FrozenSource(SyntheticSource):
            def read(self, timeout=.1):
                return super().read() if not self.index else None
        session = SessionManager(config(stale_ms=100), source_factory=FrozenSource)
        try:
            session.start()
            wait_for(lambda: session.capture.snapshot()['state'] == 'stale')
        finally:
            session.stop()


if __name__ == '__main__':
    unittest.main()
