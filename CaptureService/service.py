from collections import deque
import math
import random
import threading
import time

from .android import AndroidConnectionManager, MockAndroidConnectionManager
from .scrcpy import ScrcpyProcessManager
from .sources import MP4Source, StreamSource, SyntheticSource, WindowsCaptureSource
from .telemetry import TelemetryProvider
from .transport import CONNECTED, MOCK_TELEMETRY, SIMULATED, VideoFrameTransport, qpc, qpc_frequency


class VideoCaptureService:
    def __init__(self, config, transport_factory=VideoFrameTransport, source_factory=None, android=None, scrcpy=None):
        self.config = config.validate()
        self.transport_factory, self.source_factory = transport_factory, source_factory
        self.android = android or AndroidConnectionManager(config.adb)
        self.mock_android = MockAndroidConnectionManager()
        self.scrcpy = scrcpy or ScrcpyProcessManager(config)
        self.telemetry = TelemetryProvider(config.mock_telemetry)
        self.stop_event, self.lock = threading.Event(), threading.Lock()
        self.lifecycle_lock = threading.RLock()
        self.thread, self.transport, self.source = None, None, None
        self.status = {"state": "stopped", "message": "Ready", "fps": 0.0,
                       "capture_to_publish_ms": None, "frame_age_ms": None,
                       "frames": 0, "dropped": 0, "simulated": config.source in {"synthetic", "mp4"}}
        self.started = 0
        self.last_frame = 0
        self.timer_active = False
        self.random = random.Random(0)

    def _status(self, **kwargs):
        with self.lock:
            self.status.update(kwargs)

    def snapshot(self):
        with self.lock:
            result = dict(self.status)
        age = (qpc() - self.last_frame)*1000/qpc_frequency() if self.last_frame else None
        result["frame_age_ms"] = age
        if result["state"] == "streaming" and (age is None or age > self.config.stale_ms):
            result.update(state="stale", message="VIDEO STALE - use the physical controller; flight may continue.")
        result["session_s"] = (qpc()-self.started)/qpc_frequency() if self.started else 0
        result["telemetry"] = self.telemetry.get_telemetry()
        return result

    def start(self):
        with self.lifecycle_lock:
            self._start()

    def _start(self):
        if self.thread and self.thread.is_alive():
            return
        self.config.validate()
        self.stop_event.clear()
        self.last_frame = 0
        self.transport = self.transport_factory(self.config.mapping, self.config.width, self.config.height, writer=True)
        import ctypes
        self.timer_active = ctypes.windll.winmm.timeBeginPeriod(1) == 0
        self.started = qpc()
        self._status(state="starting", message="Initializing video source", frames=0, dropped=0, fps=0.0,
                     capture_to_publish_ms=None)
        self.thread = threading.Thread(target=self._run, name="VideoCapture", daemon=True)
        self.thread.start()

    def _open_source(self):
        c = self.config
        if self.source_factory:
            return self.source_factory(c)
        if c.source == "synthetic":
            self.mock_android.select()
            return SyntheticSource(c)
        if c.source == "mp4":
            return MP4Source(c)
        if c.source == "stream":
            return StreamSource(c)
        try:
            device = self.android.select(c.serial)
        except RuntimeError:
            if ":" in c.serial:
                self.android.connect(c.serial)
            device = self.android.select(c.serial)
        if not self.android.fly_running(device.serial, c.fly_package):
            raise RuntimeError("DJI Fly is not running. Open its live camera view on the phone.")
        self.scrcpy.start(device.serial)
        # Wait for scrcpy's named window, bounded and interruptible.
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if self.stop_event.wait(.1):
                raise RuntimeError("Capture stopped")
            if not self.scrcpy.alive():
                raise RuntimeError("scrcpy exited; see Saved/scrcpy.log")
            hwnd = self.scrcpy.window_handle()
            if hwnd:
                return WindowsCaptureSource(c, self.scrcpy.TITLE, window_hwnd=hwnd)
        raise RuntimeError("scrcpy window was not created; see Saved/scrcpy.log")

    def _run(self):
        c = self.config
        flags = CONNECTED | (SIMULATED if c.source in {"synthetic", "mp4"} else 0)
        flags |= MOCK_TELEMETRY if c.mock_telemetry else 0
        # This queue exists only for requested artificial latency. At zero, one slot.
        pending = deque(maxlen=math.ceil(c.latency_ms*c.fps/1000)+2 if c.latency_ms else 1)
        next_poll, epoch, count = 0.0, time.monotonic(), 0
        try:
            while not self.stop_event.is_set():
                try:
                    if self.source is None:
                        self._status(state="connecting", message="Opening " + c.source)
                        self.source = self._open_source()
                        pending.clear()
                        next_poll = 0
                        self._status(state="waiting", message="Waiting for a fresh video frame")
                    loop_start = time.monotonic()
                    if loop_start >= next_poll:
                        if c.source == "android":
                            self.android.select(c.serial)
                            if not self.scrcpy.alive():
                                raise RuntimeError("scrcpy exited; see Saved/scrcpy.log")
                            if not self.android.fly_running(c.serial or self.android.select().serial, c.fly_package):
                                raise RuntimeError("DJI Fly closed. Open the live camera view.")
                        elif c.source == "synthetic":
                            self.mock_android.select()
                        next_poll = loop_start + c.reconnect_s
                    frame = self.source.read(.1)
                    if frame:
                        if self.random.random() < c.drop_rate:
                            self._status(dropped=self.status["dropped"]+1)
                        else:
                            pending.append((time.monotonic()+c.latency_ms/1000, frame))
                    ready = None
                    while pending and pending[0][0] <= time.monotonic():
                        _, ready = pending.popleft()
                    if ready:
                        elapsed = time.monotonic()-epoch
                        fps = count/elapsed if elapsed else 0
                        if self.transport.publish(ready.pixels, ready.width, ready.height, ready.captured,
                            flags=flags, fps=fps, telemetry=self.telemetry.get_telemetry(), started=self.started):
                            count += 1
                            self.last_frame = ready.captured
                            self._status(state="streaming", message="SIMULATED VIDEO" if flags & SIMULATED else (
                                "Network stream connected" if c.source == "stream" else "Android screen connected - keep DJI Fly camera view visible"),
                                frames=self.status["frames"]+1, fps=fps,
                                capture_to_publish_ms=(qpc()-ready.captured)*1000/qpc_frequency())
                            if elapsed >= 1:
                                epoch, count = time.monotonic(), 0
                    self.stop_event.wait(max(0, 1/c.fps-(time.monotonic()-loop_start)))
                except Exception as exc:
                    self.transport.invalidate()
                    pending.clear()
                    self._close_source()
                    self._status(state="reconnecting", message=f"{exc} Retrying in {c.reconnect_s:g}s.")
                    self.stop_event.wait(c.reconnect_s)
        finally:
            self._close_source()
            self.transport.invalidate()
            self._status(state="stopped", message="Capture stopped; aircraft may still be flying", fps=0.0)

    def _close_source(self):
        source, self.source = self.source, None
        try:
            if source:
                source.close()
        except Exception as exc:
            self._status(message=f"Source cleanup: {exc}")
        finally:
            self.scrcpy.stop()

    def stop(self):
        with self.lifecycle_lock:
            self._stop()

    def _stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(20)
            if self.thread.is_alive():
                raise RuntimeError("Capture is still stopping; waiting for the native backend. Do not restart yet.")
            self.thread = None
        if self.transport:
            self.transport.close()
            self.transport = None
        if self.timer_active:
            import ctypes
            ctypes.windll.winmm.timeEndPeriod(1)
            self.timer_active = False


class SessionManager:
    """Capture lifecycle is independent of the headset and Unreal process."""
    def __init__(self, config, **kwargs):
        self.capture = VideoCaptureService(config, **kwargs)

    def start(self):
        self.capture.start()

    def stop(self):
        self.capture.stop()

    def restart(self):
        self.stop()
        self.start()
