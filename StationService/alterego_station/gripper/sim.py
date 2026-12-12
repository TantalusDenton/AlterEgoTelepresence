from __future__ import annotations

import time

from .base import GripperBackend, GripperState


class SimGripper(GripperBackend):
    """Servo ramp and a simulated object that loads the cell when the jaws close past 60 %."""

    def __init__(self, rated_load_n: float = 9.81, clock=time.monotonic, rate_per_s: float = 1.2):
        self.clock, self.rate, self.rated = clock, rate_per_s, rated_load_n
        self.state = GripperState(connected=True, firmware="sim-1", force_healthy=True,
                                  force_calibrated=True, force_n=0.0, force_raw=0, age_s=0.0,
                                  message="SIMULATED GRIPPER")
        self.last = clock()
        self.saturate = False

    async def refresh(self) -> GripperState:
        now = self.clock()
        dt, self.last = now - self.last, now
        s = self.state
        if not s.connected:
            s.age_s += dt
            return s
        delta = s.target - s.position
        step = self.rate * dt
        s.position = s.target if abs(delta) <= step else s.position + step * (1 if delta > 0 else -1)
        s.moving = abs(s.target - s.position) > 1e-4
        contact = max(0.0, s.position - 0.6) * 10.0
        s.force_n = self.rated * 1.2 if self.saturate else round(contact, 3)
        s.force_saturated = self.saturate or s.force_n >= self.rated * 0.95
        s.age_s = 0.0
        return s

    async def set_grip(self, closed: float) -> None:
        self._require()
        self.state.target = min(1.0, max(0.0, closed))

    async def stop(self) -> None:
        self.state.target = self.state.position

    async def release(self) -> None:
        self._require()
        self.state.target = 0.0

    async def calibrate_zero(self) -> None:
        self._require()

    def _require(self):
        if not self.state.connected:
            raise RuntimeError("gripper disconnected")
