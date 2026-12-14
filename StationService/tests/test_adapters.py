"""Protocol, Arduino serial, Moonraker and go2rtc adapters against mocks."""
import asyncio
import json
import threading
import time

import httpx
import pytest

from alterego_station.camera import Go2rtcCamera
from alterego_station.config import Calibration, MotionConfig, TeleopConfig
from alterego_station.gripper.arduino import ArduinoGripper
from alterego_station.gripper.protocol import crc8, decode, encode
from alterego_station.motion.moonraker import MoonrakerMotion, gcode_move


# ---- gripper protocol -------------------------------------------------------
def test_crc_matches_firmware_check_value():
    assert crc8(b"123456789") == 0xF4   # same assertion as Firmware/tests/host_test.cpp


def test_encode_decode_roundtrip_and_rejects_corruption():
    line = encode(7, "SET_GRIP", 500)
    assert line.startswith(b"@7 SET_GRIP 500*") and line.endswith(b"\n")
    body = "!7 OK SET_GRIP pos=10 tgt=500"
    frame = decode(f"{body}*{crc8(body.encode()):02X}")
    assert frame.kind == "reply" and frame.seq == 7 and frame.ok and frame.fields["tgt"] == "500"
    assert decode(f"{body}*00") is None
    err = "!8 ERR SET_GRIP FAULT"
    f = decode(f"{err}*{crc8(err.encode()):02X}")
    assert not f.ok and f.error == "FAULT"
    with pytest.raises(ValueError):
        encode(1, "MOVE_ROBOT")
    with pytest.raises(ValueError):
        encode(0, "HELLO")


# ---- Arduino adapter with an emulated device ---------------------------------
class FakeDevice:
    """Byte-level stand-in for the firmware (protocol v1)."""

    def __init__(self, proto=1):
        self.proto = proto
        self.rx = b""
        self.tx = bytearray()
        self.lock = threading.Lock()
        self.unplugged = False
        self.pos, self.tgt, self.sat = 0, 0, 0
        self.commands = []

    def _reply(self, seq, cmd, extra=""):
        body = f"!{seq} OK {cmd}" + (f" {extra}" if extra else "")
        with self.lock:
            self.tx += f"{body}*{crc8(body.encode()):02X}\n".encode()

    def status(self):
        body = f"#STATUS pos={self.pos} tgt={self.tgt} mv=0 att=1 fmn=1234 raw=99 sat={self.sat} hx=1 cal=1 lim=0 flt=NONE"
        with self.lock:
            self.tx += f"{body}*{crc8(body.encode()):02X}\n".encode()

    def write(self, data):
        if self.unplugged:
            raise OSError("device disconnected")
        text = data.decode().strip()
        body, _, crc = text.rpartition("*")
        assert int(crc, 16) == crc8(body.encode())
        parts = body.split()
        seq, cmd = int(parts[0][1:]), parts[1]
        self.commands.append(cmd)
        if cmd == "HELLO":
            self._reply(seq, cmd, f"proto={self.proto} fw=1.0.0")
        elif cmd == "SET_GRIP":
            self.tgt = self.pos = int(parts[2])
            self._reply(seq, cmd, f"pos={self.pos} tgt={self.tgt} att=1")
        else:
            self._reply(seq, cmd)
        self.status()
        return len(data)

    def read(self, n):
        if self.unplugged:
            raise OSError("device disconnected")
        time.sleep(0.005)
        with self.lock:
            out, self.tx[:] = bytes(self.tx[:n]), self.tx[n:]
        return out

    def close(self):
        pass


def _wait(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_arduino_connects_commands_and_reports_disconnect(monkeypatch):
    dev = FakeDevice()
    g = ArduinoGripper("/dev/serial/by-id/usb-fake", serial_factory=lambda p, b: dev)
    g._stop.wait = lambda t=None: time.sleep(0.01) or g._stop.is_set()   # skip the 2 s boot delay
    asyncio.run(g.start())
    assert _wait(lambda: g.state.connected)
    assert g.state.firmware == "1.0.0" and "SET_FORCE_LIMIT" in dev.commands

    async def go():
        await g.set_grip(0.75)
        await g.refresh()
    asyncio.run(go())
    assert g.state.target == 0.75 and g.state.force_n == 1.234 and g.state.healthy
    dev.sat = 1
    dev.status()
    assert _wait(lambda: g.state.force_saturated)
    dev.unplugged = True
    assert _wait(lambda: not g.state.connected)
    assert not g.state.healthy and "serial" in g.state.message
    with pytest.raises(RuntimeError):
        asyncio.run(g.set_grip(0.1))
    asyncio.run(g.close())


def test_arduino_rejects_wrong_protocol_version():
    dev = FakeDevice(proto=9)
    g = ArduinoGripper("/dev/serial/by-id/usb-fake", serial_factory=lambda p, b: dev)
    g._stop.wait = lambda t=None: time.sleep(0.05) or g._stop.is_set()
    asyncio.run(g.start())
    assert _wait(lambda: "protocol" in g.state.message)
    assert not g.state.connected
    asyncio.run(g.close())


# ---- Moonraker ------------------------------------------------------------------
class FakeMoonraker:
    def __init__(self):
        self.scripts, self.posts = [], []
        self.state, self.homed = "ready", "xyz"
        self.pos = [10.0, 20.0, 60.0, 0.0]

    def handler(self, request: httpx.Request):
        if request.url.path == "/printer/objects/query":
            return httpx.Response(200, json={"result": {"status": {
                "webhooks": {"state": self.state, "state_message": "ok"},
                "toolhead": {"homed_axes": self.homed, "position": self.pos},
                "motion_report": {"live_position": self.pos, "live_velocity": 0.0}}}})
        self.posts.append(request.url.path)
        if request.url.path == "/printer/gcode/script":
            self.scripts.append(json.loads(request.content)["script"])
        return httpx.Response(200, json={"result": "ok"})


def make_moonraker(fake):
    return MoonrakerMotion(MotionConfig(kind="moonraker"), TeleopConfig(),
                           transport=httpx.MockTransport(fake.handler))


def test_moonraker_streams_bounded_absolute_segments():
    fake = FakeMoonraker()
    m = make_moonraker(fake)
    cal = Calibration()

    async def go():
        st = await m.refresh()
        assert st.homed and st.position == (10.0, 20.0, 60.0)
        await m.stream_velocity((30.0, 0.0, 0.0), cal)
        await m.stream_velocity((30.0, 0.0, 0.0), cal)   # lead not drained: second segment allowed once
        await m.stream_velocity((30.0, 0.0, 0.0), cal)
        await m.close()
    asyncio.run(go())
    assert fake.scripts[0] == "G90\nG1 X11.800 Y20.000 Z60.000 F1800"
    # Lookahead bound: never more than max_lead_s + segment of travel outstanding.
    assert len(fake.scripts) <= 3
    for s in fake.scripts:
        assert not any(k in s for k in ("M104", "M140", "M109", "M190", "SET_HEATER", " E"))


def test_moonraker_refuses_motion_when_unhomed_and_estops():
    fake = FakeMoonraker()
    fake.homed = ""
    m = make_moonraker(fake)

    async def go():
        await m.refresh()
        with pytest.raises(RuntimeError):
            await m.stream_velocity((10.0, 0, 0), Calibration())
        await m.emergency_stop()
        await m.reset_after_estop()
        fake.state = "shutdown"
        st = await m.refresh()
        assert not st.healthy
        await m.close()
    asyncio.run(go())
    assert "/printer/emergency_stop" in fake.posts and "/printer/firmware_restart" in fake.posts
    assert fake.scripts == []


def test_moonraker_unreachable_reports_disconnected():
    def boom(request):
        raise httpx.ConnectError("refused")
    m = MoonrakerMotion(MotionConfig(kind="moonraker"), TeleopConfig(), transport=httpx.MockTransport(boom))
    st = asyncio.run(m.refresh())
    assert not st.connected and st.state == "disconnected"


def test_gcode_move_format():
    assert gcode_move((1, 2, 3), 10) == "G90\nG1 X1.000 Y2.000 Z3.000 F600"


# ---- go2rtc camera health --------------------------------------------------------
class FakeGo2rtc:
    def __init__(self):
        self.bytes = 0
        self.consumers = [{"type": "RTSP"}]
        self.up = True

    def handler(self, request):
        if not self.up:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={
            "producers": [{"url": "ring:?device_id=x", "receivers": [{"codec": {}, "bytes": self.bytes}]}],
            "consumers": self.consumers})


def test_ring_live_view_expiry_and_recovery():
    fake = FakeGo2rtc()
    t = [0.0]
    cam = Go2rtcCamera("ring", "http://go2rtc", "station_cam", stale_s=3.0,
                       transport=httpx.MockTransport(fake.handler), clock=lambda: t[0])

    def poll(dt, add):
        t[0] += dt
        fake.bytes += add
        return asyncio.run(cam.refresh())

    assert poll(0, 0).state == "STARTING"
    assert poll(1, 5000).state == "LIVE"
    assert poll(1, 5000).live
    st = poll(4, 0)                         # Ring ended the session: bytes stop
    assert st.state == "EXPIRED" and not st.live and "Ring" in st.message
    assert poll(1, 7000).state == "LIVE"    # client reconnect started a new session
    fake.consumers = []
    assert poll(1, 0).state == "IDLE"
    fake.up = False
    assert poll(1, 0).state == "UNAVAILABLE"
    assert st.monoscopic and not st.pan_tilt


def test_v4l2_missing_device_is_unavailable():
    cam = Go2rtcCamera("v4l2", "http://go2rtc", "station_cam", device="/dev/does-not-exist",
                       transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    st = asyncio.run(cam.refresh())
    assert st.state == "UNAVAILABLE" and "not present" in st.message and st.label == "USB WEBCAM (FALLBACK)"


def test_gripper_console_sends_one_framed_command_and_reports_reply():
    import argparse
    from alterego_station.__main__ import _gripper
    from alterego_station.gripper import protocol

    class Port:
        def __init__(self, reply_ok=True):
            self.sent = b""
            self.reply_ok = reply_ok
            self.lines = []

        def write(self, data):
            self.sent += data
            body = "!1 OK CALIBRATE_SCALE" if self.reply_ok else "!1 ERR CALIBRATE_SCALE HX_UNAVAILABLE"
            self.lines = [f"#STATUS pos=-1*{protocol.crc8(b'#STATUS pos=-1'):02X}\n".encode(),
                          f"{body}*{protocol.crc8(body.encode()):02X}\n".encode()]

        def readline(self):
            return self.lines.pop(0) if self.lines else b""

    args = argparse.Namespace(command="calibrate_scale", arg=["500"], port="x", baud=115200)
    port = Port()
    assert _gripper(args, transport=port) == 0
    assert port.sent == protocol.encode(1, "CALIBRATE_SCALE", "500")
    assert _gripper(args, transport=Port(reply_ok=False)) == 1
    assert _gripper(argparse.Namespace(command="MOVE_Z", arg=[], port="x", baud=1), transport=Port()) == 2
