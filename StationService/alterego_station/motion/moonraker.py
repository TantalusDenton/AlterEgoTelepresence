"""Klipper motion through Moonraker's HTTP API (bound to localhost only).

Only motion G-code is ever sent: G28 (homing, with Klipper's safe_z_home lift),
absolute G90/G1 segments, M400-free streaming, M112 via /printer/emergency_stop
and FIRMWARE_RESTART to clear a shutdown. No heater or extruder commands exist.
"""
from __future__ import annotations

import logging
import os

import httpx

from ..config import Calibration, MotionConfig, TeleopConfig
from ..coords import Vec3
from .base import MotionBackend, MotionState, plan_segment

log = logging.getLogger(__name__)

QUERY = ("/printer/objects/query?webhooks=state,state_message"
         "&toolhead=homed_axes,position,axis_minimum,axis_maximum"
         "&motion_report=live_position,live_velocity&idle_timeout=state")


def gcode_move(target: Vec3, speed_mm_s: float) -> str:
    feed = max(1.0, speed_mm_s * 60.0)
    x, y, z = target
    return f"G90\nG1 X{x:.3f} Y{y:.3f} Z{z:.3f} F{feed:.0f}"


class MoonrakerMotion(MotionBackend):
    def __init__(self, cfg: MotionConfig, teleop: TeleopConfig, transport: httpx.AsyncBaseTransport | None = None):
        super().__init__(teleop)
        self.cfg = cfg
        headers = {}
        key = os.environ.get(cfg.moonraker_api_key_env, "")
        if key:
            headers["X-Api-Key"] = key
        self.client = httpx.AsyncClient(base_url=cfg.moonraker_url, headers=headers,
                                        timeout=httpx.Timeout(2.0), transport=transport)
        self.commanded: Vec3 | None = None

    async def close(self) -> None:
        await self.client.aclose()

    async def _script(self, script: str, timeout: float = 2.0) -> None:
        r = await self.client.post("/printer/gcode/script", json={"script": script}, timeout=timeout)
        if r.status_code != 200:
            raise RuntimeError(f"Moonraker rejected G-code ({r.status_code}): {r.text[:200]}")

    async def refresh(self) -> MotionState:
        try:
            r = await self.client.get(QUERY)
            r.raise_for_status()
            status = r.json()["result"]["status"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            self.state = MotionState(connected=False, state="disconnected", message=f"Moonraker unreachable: {exc}")
            self.commanded = None
            return self.state
        webhooks = status.get("webhooks", {})
        toolhead = status.get("toolhead", {})
        motion = status.get("motion_report", {})
        klippy = webhooks.get("state", "error")
        live = motion.get("live_position") or toolhead.get("position") or [0, 0, 0, 0]
        live3 = (float(live[0]), float(live[1]), float(live[2]))
        homed = toolhead.get("homed_axes", "")
        if klippy != "ready" or not homed:
            self.commanded = None
        if self.commanded is None:
            self.commanded = live3
        speed = float(motion.get("live_velocity") or 0.0)
        self.state = MotionState(connected=True, state=klippy if klippy != "ready" else "ready",
                                 message=webhooks.get("state_message", ""), homed_axes=homed,
                                 position=live3, commanded=self.commanded, moving=speed > 0.01,
                                 extra={"idle_timeout": status.get("idle_timeout", {}).get("state", "")})
        return self.state

    async def home(self) -> None:
        self.commanded = None
        self.state.state = "homing"
        # safe_z_home in the Klipper config lifts Z by z_hop before homing.
        await self._script("G28", timeout=self.cfg.homing_timeout_s)

    async def stream_velocity(self, velocity: Vec3, cal: Calibration) -> None:
        st = self.state
        if not st.homed or st.state != "ready" or self.commanded is None:
            raise RuntimeError("not homed")
        plan = plan_segment(self.commanded, st.position, velocity, self.teleop, cal)
        if not plan:
            return
        target, speed = plan
        await self._script(gcode_move(target, speed))
        self.commanded = target

    async def stop(self) -> None:
        # Nothing further is issued; Klipper completes <= max_lead_s of queued travel.
        if self.state.connected and not self.state.moving:
            self.commanded = self.state.position

    async def emergency_stop(self) -> None:
        self.commanded = None
        try:
            await self.client.post("/printer/emergency_stop", timeout=1.0)
        except httpx.HTTPError as exc:
            log.error("emergency_stop request failed: %s", exc)
            raise

    async def reset_after_estop(self) -> None:
        self.commanded = None
        r = await self.client.post("/printer/firmware_restart", timeout=5.0)
        r.raise_for_status()
