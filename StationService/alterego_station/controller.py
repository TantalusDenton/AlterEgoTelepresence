"""Station safety controller: lease, gating, watchdogs and the motion stream.

Everything that can move hardware goes through ``StationController``. The control
loop runs locally on the Linux server, so loss of the network, the client, the
dead-man switch or fresh video stops motion here, independently of Unreal.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
import logging
import math
import secrets
import time

from . import PROTOCOL_VERSION, __version__
from .camera import CameraAdapter, CameraStatus
from .config import Calibration, StationConfig
from .coords import (Vec3, limit_velocity_at_bounds, machine_in_limits, operator_to_machine_velocity,
                     pose, tip_bed_to_machine)
from .gripper import GripperBackend
from .motion import MotionBackend

log = logging.getLogger("alterego_station.controller")


class CommandError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


@dataclass
class ClientSession:
    session_id: str
    operator: str = ""
    last_heartbeat: float = 0.0
    video_age_ms: float = 1e9
    video_fresh: bool = False
    tracking: bool = False
    focused: bool = False
    last_seq: int = 0


@dataclass
class VelocityCommand:
    intent: Vec3
    precision: bool
    deadman: bool
    received: float
    ttl_s: float


@dataclass
class Lease:
    session_id: str
    lease_id: str
    acquired: float


@dataclass
class GotoTarget:
    machine: Vec3
    speed: float


@dataclass
class EStop:
    latched: bool = False
    reason: str = ""
    at: float = 0.0


@dataclass
class Snapshot:
    data: dict = field(default_factory=dict)


class StationController:
    def __init__(self, cfg: StationConfig, motion: MotionBackend, gripper: GripperBackend,
                 camera: CameraAdapter, calibration: Calibration, clock=time.monotonic):
        self.cfg, self.motion, self.gripper, self.camera = cfg, motion, gripper, camera
        self.cal = calibration
        self.clock = clock
        self.sessions: dict[str, ClientSession] = {}
        self.lease: Lease | None = None
        self.velocity: VelocityCommand | None = None
        self.goto: GotoTarget | None = None
        self.grip_target: float | None = None
        self.grip_sent: float | None = None
        self.estop = EStop()
        self.homing_task: asyncio.Task | None = None
        self.homing_error = ""
        self.camera_status = CameraStatus(kind=camera.kind, label="", state="UNAVAILABLE")
        self.last_camera_poll = -1e9
        self.armed = False
        self.gate_reasons: list[str] = ["NO_LEASE"]
        self.was_streaming = False
        self.gripper_frozen = True
        self.recent_ids: OrderedDict[str, dict] = OrderedDict()
        self.started = clock()
        self.events: list[dict] = []
        self._task: asyncio.Task | None = None
        self._stopping = False

    # ---- lifecycle ----------------------------------------------------------
    async def start(self) -> None:
        await self.motion.start()
        await self.gripper.start()
        # Never home or move on startup: the operator must request homing explicitly.
        self._task = asyncio.create_task(self._loop(), name="station-control")
        log.info("station controller started", extra={"event": "start", "calibrated": self.cal.validated})

    async def close(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self._safe(self.motion.stop())
        await self._safe(self.gripper.stop())
        await self.motion.close()
        await self.gripper.close()
        await self.camera.close()

    async def _safe(self, coro):
        try:
            return await coro
        except Exception as exc:  # noqa: BLE001 - stop paths must never raise
            log.warning("stop path error: %s", exc)

    async def _loop(self) -> None:
        period = 1.0 / self.cfg.teleop.control_hz
        while not self._stopping:
            started = self.clock()
            try:
                await self.tick()
            except Exception:  # keep the watchdog alive
                log.exception("control tick failed")
                await self._safe(self.motion.stop())
            await asyncio.sleep(max(0.0, period - (self.clock() - started)))

    # ---- sessions and lease --------------------------------------------------
    def open_session(self, operator: str = "") -> ClientSession:
        sid = secrets.token_hex(8)
        s = ClientSession(session_id=sid, operator=operator[:40], last_heartbeat=self.clock())
        self.sessions[sid] = s
        log.info("client connected", extra={"event": "session_open", "session": sid})
        return s

    async def close_session(self, sid: str, reason: str = "disconnected") -> None:
        self.sessions.pop(sid, None)
        if self.lease and self.lease.session_id == sid:
            await self._release(reason)
        log.info("client closed", extra={"event": "session_close", "session": sid, "reason": reason})

    def _lease_expired(self, now: float) -> bool:
        if not self.lease:
            return True
        s = self.sessions.get(self.lease.session_id)
        return s is None or now - s.last_heartbeat > self.cfg.teleop.lease_timeout_ms / 1000

    async def _release(self, reason: str) -> None:
        if self.lease:
            log.info("lease released", extra={"event": "lease_release", "session": self.lease.session_id,
                                              "reason": reason})
        self.lease = None
        self.velocity = None
        self.goto = None
        self.grip_target = None
        await self._safe(self.motion.stop())
        await self._safe(self.gripper.stop())

    def _require_lease(self, sid: str, lease_id: str | None) -> None:
        if not self.lease or self.lease.session_id != sid:
            raise CommandError("NO_LEASE", "this client does not hold the control lease")
        if lease_id is not None and lease_id != self.lease.lease_id:
            raise CommandError("STALE_LEASE", "lease id does not match the active lease")

    # ---- command handling ----------------------------------------------------
    async def handle(self, sid: str, msg: dict) -> dict:
        """Execute one client message and return the ack payload."""
        cid = str(msg.get("id", ""))[:64]
        if cid and cid in self.recent_ids:
            return dict(self.recent_ids[cid], duplicate=True)
        try:
            result = await self._dispatch(sid, msg) or {}
            ack = {"ok": True, **result}
        except CommandError as exc:
            ack = {"ok": False, "error": exc.code, "message": str(exc)}
        except (TypeError, ValueError, KeyError) as exc:
            ack = {"ok": False, "error": "BAD_REQUEST", "message": str(exc)}
        except Exception as exc:  # noqa: BLE001
            log.exception("command failed")
            ack = {"ok": False, "error": "INTERNAL", "message": str(exc)}
        if cid and msg.get("type") not in ("station.set_velocity", "station.heartbeat"):
            self.recent_ids[cid] = ack
            while len(self.recent_ids) > 256:
                self.recent_ids.popitem(last=False)
        return ack

    async def _dispatch(self, sid: str, msg: dict) -> dict | None:
        now = self.clock()
        session = self.sessions.get(sid)
        if session is None:
            raise CommandError("NO_SESSION")
        kind = msg.get("type")
        seq = msg.get("seq")
        if isinstance(seq, int):
            if seq <= session.last_seq and kind in ("station.set_velocity", "station.gripper.set"):
                raise CommandError("OUT_OF_ORDER", "sequence number not newer than the last command")
            session.last_seq = max(session.last_seq, seq)
        session.last_heartbeat = now
        teleop = self.cfg.teleop

        if kind in ("station.heartbeat", "station.set_velocity", "station.gripper.set"):
            if "video_age_ms" in msg:
                session.video_age_ms = float(msg["video_age_ms"])
            if "video_fresh" in msg:
                session.video_fresh = bool(msg["video_fresh"])
            if "tracking" in msg:
                session.tracking = bool(msg["tracking"])
            if "focused" in msg:
                session.focused = bool(msg["focused"])

        if kind == "station.heartbeat":
            return None
        if kind == "station.status":
            return {"status": self.telemetry(sid)}
        if kind == "station.acquire_control":
            if self.lease and self.lease.session_id == sid:
                return {"lease_id": self.lease.lease_id}
            if self.lease and not self._lease_expired(now):
                raise CommandError("LEASE_HELD", "another operator holds the Station control lease")
            if self.lease:
                await self._release("expired; taken over")
            self.lease = Lease(sid, secrets.token_hex(8), now)
            log.info("lease acquired", extra={"event": "lease_acquire", "session": sid})
            return {"lease_id": self.lease.lease_id}
        if kind == "station.release_control":
            if self.lease and self.lease.session_id == sid:
                await self._release("released by client")
            return None
        if kind == "station.stop":
            # Allowed from any connected client: stopping is always permitted.
            self.velocity = None
            self.goto = None
            await self._safe(self.motion.stop())
            await self._safe(self.gripper.stop())
            return None
        if kind == "station.estop":
            await self.trigger_estop(str(msg.get("reason", "operator"))[:80])
            return None
        if kind == "station.reset_estop":
            self._require_lease(sid, msg.get("lease_id"))
            if self.velocity and self.velocity.deadman and now - self.velocity.received < 1.0:
                raise CommandError("DEADMAN_HELD", "release the dead-man switch before resetting")
            if not msg.get("confirm"):
                raise CommandError("CONFIRM_REQUIRED")
            await self.motion.reset_after_estop()
            await self._safe(self.gripper.clear_fault())
            self.estop = EStop()
            log.warning("estop reset; homing required", extra={"event": "estop_reset", "session": sid})
            return None
        if kind == "station.home":
            self._require_lease(sid, msg.get("lease_id"))
            if self.estop.latched:
                raise CommandError("ESTOP_LATCHED")
            if msg.get("confirm_clear") is not True:
                raise CommandError("CONFIRM_REQUIRED", "confirm the workspace and gripper path are clear")
            if self.homing_task and not self.homing_task.done():
                return {"homing": True}
            self.velocity, self.goto = None, None
            self.homing_error = ""
            self.homing_task = asyncio.create_task(self._home())
            return {"homing": True}
        if kind == "station.set_velocity":
            self._require_lease(sid, msg.get("lease_id"))
            intent = tuple(float(msg.get(k, 0.0)) for k in ("vx", "vy", "vz"))
            if not all(math.isfinite(v) for v in intent):
                raise CommandError("BAD_REQUEST", "non-finite velocity")
            ttl = min(float(msg.get("ttl_ms", teleop.command_timeout_ms)), teleop.max_command_ttl_ms) / 1000
            self.velocity = VelocityCommand(intent, bool(msg.get("precision")), bool(msg.get("deadman")), now,
                                            max(0.02, ttl))
            if any(abs(v) > 1e-6 for v in intent):
                self.goto = None  # manual input supersedes an absolute target
            return None
        if kind == "station.move_to":
            self._require_lease(sid, msg.get("lease_id"))
            frame = msg.get("frame", "bed")
            target = tuple(float(msg[k]) for k in ("x", "y", "z"))
            machine = tip_bed_to_machine(target, self.cal) if frame == "bed" else target
            if frame not in ("bed", "machine"):
                raise CommandError("BAD_REQUEST", "frame must be bed or machine")
            ok, why = machine_in_limits(machine, self.cal)
            if not ok:
                raise CommandError("OUT_OF_RANGE", why)
            if not self.motion.state.homed:
                raise CommandError("NOT_HOMED")
            speed = min(float(msg.get("speed_mm_s", 10.0)), max(teleop.max_speed_mm_s))
            if not self.cal.validated:
                speed = min(speed, teleop.commissioning_speed_mm_s)
            self.goto = GotoTarget(machine, max(0.5, speed))
            return {"machine": machine}
        if kind == "station.jog":
            self._require_lease(sid, msg.get("lease_id"))
            if not self.motion.state.homed:
                raise CommandError("NOT_HOMED")
            delta = tuple(float(msg.get(k, 0.0)) for k in ("dx", "dy", "dz"))
            if any(abs(d) > 20 for d in delta):
                raise CommandError("OUT_OF_RANGE", "jog step larger than 20 mm")
            base = self.goto.machine if self.goto else self.motion.state.position
            machine = tuple(b + d for b, d in zip(base, delta))
            ok, why = machine_in_limits(machine, self.cal)
            if not ok:
                raise CommandError("OUT_OF_RANGE", why)
            self.goto = GotoTarget(machine, teleop.commissioning_speed_mm_s if not self.cal.validated else 10.0)
            return {"machine": machine}
        if kind == "station.gripper.set":
            self._require_lease(sid, msg.get("lease_id"))
            closed = float(msg["closed"])
            if not math.isfinite(closed):
                raise CommandError("BAD_REQUEST")
            # Applied by the control tick only while the dead-man gate (from the
            # latest set_velocity stream) is satisfied.
            self.grip_target = min(1.0, max(0.0, closed))
            return None
        if kind == "station.gripper.release":
            self._require_lease(sid, msg.get("lease_id"))
            self.grip_target = 0.0
            return None
        raise CommandError("UNKNOWN_TYPE", f"unsupported message type {kind!r}")

    async def _home(self) -> None:
        try:
            log.warning("homing started", extra={"event": "home"})
            await self.motion.home()
            log.info("homing complete", extra={"event": "home_done"})
        except Exception as exc:  # noqa: BLE001
            self.homing_error = str(exc)
            log.error("homing failed: %s", exc)

    async def trigger_estop(self, reason: str) -> None:
        self.estop = EStop(True, reason, self.clock())
        self.velocity, self.goto, self.grip_target = None, None, None
        log.critical("EMERGENCY STOP", extra={"event": "estop", "reason": reason})
        if self.homing_task and not self.homing_task.done():
            self.homing_task.cancel()
        await self._safe(self.motion.emergency_stop())
        await self._safe(self.gripper.stop())

    # ---- gating and the control tick -------------------------------------------
    def _camera_ok(self, session: ClientSession | None) -> list[str]:
        reasons = []
        if not self.camera_status.live and not self.cfg.camera.alternate_validated:
            reasons.append("CAMERA_UNAVAILABLE")
        if session is None or not session.video_fresh or \
                session.video_age_ms > self.cfg.teleop.max_client_video_age_ms:
            reasons.append("CLIENT_VIDEO_STALE")
        return reasons

    def compute_gate(self, now: float) -> tuple[list[str], list[str]]:
        """Return (motion_block_reasons, gripper_block_reasons)."""
        common: list[str] = []
        teleop = self.cfg.teleop
        if self.estop.latched:
            common.append("ESTOP")
        session = self.sessions.get(self.lease.session_id) if self.lease else None
        if not self.lease or self._lease_expired(now):
            common.append("NO_LEASE")
        if session is None or now - session.last_heartbeat > teleop.heartbeat_timeout_ms / 1000:
            common.append("CLIENT_STALE")
        v = self.velocity
        if v is None or now - v.received > min(v.ttl_s, teleop.command_timeout_ms / 1000):
            common.append("COMMAND_STALE")
        elif not v.deadman:
            common.append("DEADMAN")
        common += self._camera_ok(session)
        motion = list(common)
        ms = self.motion.state
        if self.homing_task and not self.homing_task.done():
            motion.append("HOMING")
        elif not ms.healthy:
            motion.append("MOTION_FAULT")
        elif not ms.homed:
            motion.append("NOT_HOMED")
        grip = list(common)
        if not self.gripper.state.healthy:
            grip.append("GRIPPER_FAULT")
        return motion, grip

    async def tick(self) -> None:
        now = self.clock()
        await self.motion.refresh()
        await self.gripper.refresh()
        if now - self.last_camera_poll >= self.cfg.camera.poll_s:
            self.last_camera_poll = now
            try:
                self.camera_status = await self.camera.refresh()
            except Exception as exc:  # noqa: BLE001
                self.camera_status = CameraStatus(kind=self.camera.kind, label="", state="UNAVAILABLE",
                                                  message=str(exc))
        if self.lease and self._lease_expired(now):
            await self._release("lease expired (no heartbeat)")
        motion_block, grip_block = self.compute_gate(now)
        self.gate_reasons = motion_block
        self.armed = not motion_block

        streaming = False
        if self.armed and self.velocity:
            v = self.velocity
            machine_v = operator_to_machine_velocity(v.intent, v.precision, self.cfg.teleop, self.cal.validated)
            if any(abs(c) > 1e-6 for c in machine_v):
                self.goto = None
            elif self.goto:
                machine_v = self._goto_velocity(self.motion.state.position)
            machine_v = limit_velocity_at_bounds(self.motion.state.position, machine_v, self.cal)
            if any(abs(c) > 1e-6 for c in machine_v):
                try:
                    await self.motion.stream_velocity(machine_v, self.cal)
                    streaming = True
                except Exception as exc:  # noqa: BLE001
                    log.warning("motion rejected: %s", exc)
        if not streaming and self.was_streaming:
            await self._safe(self.motion.stop())
        self.was_streaming = streaming

        if not grip_block and self.grip_target is not None:
            self.gripper_frozen = False
            if self.grip_sent is None or abs(self.grip_target - self.grip_sent) >= 0.005:
                try:
                    await self.gripper.set_grip(self.grip_target)
                    self.grip_sent = self.grip_target
                except Exception as exc:  # noqa: BLE001
                    log.warning("gripper command failed: %s", exc)
        elif grip_block:
            # A target received while blocked is discarded, never applied later.
            self.grip_target = None
            if not self.gripper_frozen:
                await self._safe(self.gripper.stop())
                self.grip_sent = None
                self.gripper_frozen = True

    def _goto_velocity(self, position: Vec3) -> Vec3:
        assert self.goto
        delta = [t - p for t, p in zip(self.goto.machine, position)]
        dist = math.sqrt(sum(d * d for d in delta))
        if dist < 0.05:
            self.goto = None
            return (0.0, 0.0, 0.0)
        speed = min(self.goto.speed, dist / max(self.cfg.teleop.segment_s, 1e-3))
        return tuple(d / dist * speed for d in delta)  # type: ignore[return-value]

    # ---- telemetry ---------------------------------------------------------------
    def health(self) -> dict:
        ms, gs, cs = self.motion.state, self.gripper.state, self.camera_status

        def h(ok: bool, state: str, message: str = "") -> dict:
            return {"ok": ok, "state": state, "message": message}

        now = self.clock()
        owner = self.sessions.get(self.lease.session_id) if self.lease else None
        net_ok = owner is not None and now - owner.last_heartbeat <= self.cfg.teleop.heartbeat_timeout_ms / 1000
        return {
            "motor_controller": h(ms.healthy, ms.state, ms.message),
            "arduino": h(gs.connected, "connected" if gs.connected else "disconnected", gs.message),
            "force_sensor": h(gs.connected and gs.force_healthy and not gs.force_saturated,
                              "saturated" if gs.force_saturated else ("ok" if gs.force_healthy else "fault"),
                              gs.fault),
            "camera": h(cs.live, cs.state, cs.message),
            "network": h(net_ok, "operator_connected" if net_ok else "no_active_operator"),
        }

    def station_state(self) -> str:
        ms = self.motion.state
        if self.estop.latched:
            return "FAULT"
        if not ms.connected:
            return "OFFLINE"
        if self.homing_task and not self.homing_task.done():
            return "HOMING"
        if ms.state not in ("ready",):
            return "FAULT"
        if not self.camera_status.live and not self.cfg.camera.alternate_validated:
            return "CAMERA_UNAVAILABLE"
        if not ms.homed:
            return "ONLINE"
        return "READY"

    def telemetry(self, sid: str | None = None) -> dict:
        ms, gs = self.motion.state, self.gripper.state
        p = pose(ms.position, self.cal)
        cal = self.cal
        return {
            "v": PROTOCOL_VERSION,
            "type": "station.telemetry",
            "t_ms": round((self.clock() - self.started) * 1000),
            "server_version": __version__,
            "simulation": self.cfg.simulation,
            "state": self.station_state(),
            "armed": self.armed,
            "gate": self.gate_reasons,
            "homed_axes": ms.homed_axes,
            "homing_error": self.homing_error,
            "calibrated": cal.validated,
            "position": {
                "machine": [round(c, 3) for c in p.machine],
                "tip_bed": [round(c, 3) for c in p.tip_bed],
                "bed_world_y": round(p.bed_world_y, 3),
                "moving": ms.moving,
            },
            "limits": {"x": [cal.x.min, cal.x.max], "y": [cal.y.min, cal.y.max], "z": [cal.z.min, cal.z.max],
                       "tip_offset": list(cal.tip_offset), "min_tip_z": cal.min_tip_z},
            "gripper": {"connected": gs.connected, "attached": gs.attached, "position": round(gs.position, 3),
                        "target": round(gs.target, 3), "opening_pct": gs.opening_pct,
                        "moving": gs.moving, "fault": gs.fault, "firmware": gs.firmware},
            "force": {"value_n": None if gs.force_n is None else round(gs.force_n, 3), "units": "N",
                      "axis": "load-cell axis only", "raw": gs.force_raw, "saturated": gs.force_saturated,
                      "healthy": gs.force_healthy, "calibrated": gs.force_calibrated,
                      "rated_n": self.cfg.gripper.rated_load_n, "limit_n": self.cfg.gripper.max_force_n},
            "camera": self.camera_status.to_dict(),
            "health": self.health(),
            "lease": {"held": self.lease is not None,
                      "mine": bool(self.lease and sid and self.lease.session_id == sid),
                      "lease_id": self.lease.lease_id if self.lease and sid and self.lease.session_id == sid else None},
            "estop": {"latched": self.estop.latched, "reason": self.estop.reason},
            "capabilities": {"axes": "xyz", "wrist_rotation": False, "six_dof": False,
                             "gripper": True, "force_axis": 1, "camera_pan_tilt": False},
        }
