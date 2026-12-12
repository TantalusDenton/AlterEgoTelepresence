import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alterego_station.camera import SimCamera  # noqa: E402
from alterego_station.config import Calibration, StationConfig  # noqa: E402
from alterego_station.controller import StationController  # noqa: E402
from alterego_station.gripper import SimGripper  # noqa: E402
from alterego_station.motion import SimMotion  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


class Rig:
    """Controller wired to simulated hardware with a manually advanced clock."""

    def __init__(self, validated=True):
        self.clock = FakeClock()
        self.cfg = StationConfig.simulated()
        self.motion = SimMotion(self.cfg.teleop, homing_s=0.5, clock=self.clock)
        self.gripper = SimGripper(clock=self.clock)
        self.camera = SimCamera(clock=self.clock)
        cal = Calibration()
        cal.validated, cal.validated_by = validated, "test"
        self.ctl = StationController(self.cfg, self.motion, self.gripper, self.camera, cal, clock=self.clock)
        self.cfg.camera.poll_s = 0.0
        self.sid = self.ctl.open_session("tester").session_id
        self.lease = None
        self.seq = 0

    def run(self, coro):
        return asyncio.get_event_loop().run_until_complete(coro)

    def send(self, type_, **kw):
        self.seq += 1
        msg = {"v": 1, "type": type_, "id": f"c{self.seq}", "seq": self.seq,
               "video_fresh": kw.pop("video_fresh", True), "video_age_ms": kw.pop("video_age_ms", 40)}
        if self.lease and "lease_id" not in kw:
            kw["lease_id"] = self.lease
        msg.update(kw)
        return self.run(self.ctl.handle(self.sid, msg))

    def acquire(self):
        ack = self.send("station.acquire_control")
        assert ack["ok"], ack
        self.lease = ack["lease_id"]
        return ack

    def tick(self, dt=0.04, n=1):
        for _ in range(n):
            self.clock.advance(dt)
            self.run(self.ctl.tick())

    def home(self):
        assert self.send("station.home", confirm_clear=True)["ok"]
        for _ in range(100):
            self.clock.advance(0.05)
            self.run(asyncio.sleep(0.03))
            if self.ctl.homing_task.done():
                break
        self.tick()
        assert self.motion.state.homed

    def hold(self, vx=0.0, vy=0.0, vz=0.0, deadman=True, precision=False, ticks=1, dt=0.04, **kw):
        """Stream velocity commands at the control rate, as the Unreal client does."""
        for _ in range(ticks):
            ack = self.send("station.set_velocity", vx=vx, vy=vy, vz=vz, deadman=deadman,
                            precision=precision, ttl_ms=250, **kw)
            assert ack["ok"], ack
            self.tick(dt)

    @property
    def pos(self):
        return self.motion.position


@pytest.fixture
def rig():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    r = Rig()
    yield r
    loop.close()


@pytest.fixture
def make_rig():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield Rig
    loop.close()
