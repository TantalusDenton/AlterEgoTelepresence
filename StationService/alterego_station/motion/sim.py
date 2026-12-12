"""Simulated Klipper toolhead: homing, bounded lookahead and E-stop semantics."""
from __future__ import annotations

import asyncio
import math
import time

from ..config import Calibration, TeleopConfig
from ..coords import Vec3
from .base import MotionBackend, MotionState, plan_segment


class SimMotion(MotionBackend):
    def __init__(self, teleop: TeleopConfig, homing_s: float = 1.0, clock=time.monotonic):
        super().__init__(teleop)
        self.clock = clock
        self.homing_s = homing_s
        self.position: Vec3 = (110.0, 110.0, 60.0)   # unknown until homed
        self.commanded: Vec3 = self.position
        self.feed = 0.0
        self.homed_axes = ""
        self.shutdown = False
        self.connected = True
        self.last_update = clock()
        self.moves_issued = 0
        self._homing_until = 0.0

    def _advance(self):
        now = self.clock()
        dt, self.last_update = now - self.last_update, now
        if self._homing_until:
            if now >= self._homing_until:
                self._homing_until = 0.0
                self.homed_axes = "xyz"
                self.position = self.commanded = (0.0, 0.0, 20.0)
            return
        if self.shutdown:
            self.commanded = self.position
            return
        delta = [c - p for c, p in zip(self.commanded, self.position)]
        dist = math.sqrt(sum(d * d for d in delta))
        step = self.feed * dt
        if dist <= step or dist < 1e-9:
            self.position = self.commanded
        else:
            self.position = tuple(p + d / dist * step for p, d in zip(self.position, delta))  # type: ignore

    async def refresh(self) -> MotionState:
        self._advance()
        if not self.connected:
            self.state = MotionState(connected=False, state="disconnected", message="simulated USB unplugged")
            return self.state
        moving = any(abs(c - p) > 1e-6 for c, p in zip(self.commanded, self.position))
        st = "shutdown" if self.shutdown else ("homing" if self._homing_until else "ready")
        self.state = MotionState(connected=True, state=st, homed_axes=self.homed_axes,
                                 position=self.position, commanded=self.commanded, moving=moving,
                                 message="SIMULATED MOTION")
        return self.state

    async def home(self) -> None:
        if self.shutdown:
            raise RuntimeError("motion controller is shut down; reset first")
        self.homed_axes = ""
        self._homing_until = self.clock() + self.homing_s
        while self._homing_until:
            await asyncio.sleep(0.02)
            self._advance()

    async def stream_velocity(self, velocity: Vec3, cal: Calibration) -> None:
        self._advance()
        if self.shutdown or self.homed_axes != "xyz":
            raise RuntimeError("not homed")
        plan = plan_segment(self.commanded, self.position, velocity, self.teleop, cal)
        if plan:
            self.commanded, self.feed = plan
            self.moves_issued += 1

    async def stop(self) -> None:
        self._advance()  # residual lookahead completes, nothing new is issued

    async def emergency_stop(self) -> None:
        self._advance()
        self.shutdown = True
        self.commanded = self.position
        self.homed_axes = ""

    async def reset_after_estop(self) -> None:
        self.shutdown = False
        self.homed_axes = ""
