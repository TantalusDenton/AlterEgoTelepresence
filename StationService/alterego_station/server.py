"""Starlette app: authenticated WebSocket control/telemetry plus health endpoints.

Runs on the control host (Raspberry Pi 2). Plain Starlette (no FastAPI) keeps
pydantic (a compiled Rust extension) off the Pi; every dependency is pure Python
or has an armv7 wheel on piwheels.

Bind only to localhost or the Tailscale interface. Moonraker, Klipper, the camera
host and the Arduino are never proxied by this server.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import PROTOCOL_VERSION, __version__
from .camera_link import make_camera_link
from .config import Calibration, StationConfig
from .controller import StationController
from .gripper import SimGripper
from .motion import SimMotion

log = logging.getLogger("alterego_station.server")


def build_controller(cfg: StationConfig) -> StationController:
    if cfg.motion.kind == "moonraker":
        from .motion.moonraker import MoonrakerMotion
        motion = MoonrakerMotion(cfg.motion, cfg.teleop)
    else:
        motion = SimMotion(cfg.teleop)
    if cfg.gripper.kind == "arduino":
        from .gripper.arduino import ArduinoGripper
        gripper = ArduinoGripper(cfg.gripper.port, cfg.gripper.baud, cfg.gripper.ack_timeout_s,
                                 cfg.gripper.max_force_n)
    else:
        gripper = SimGripper(cfg.gripper.rated_load_n)
    cal = Calibration.load(Path(cfg.calibration_path)) if cfg.calibration_path else Calibration()
    if cfg.simulation and not cfg.calibration_path:
        cal.validated, cal.validated_by = True, "simulation"
    return StationController(cfg, motion, gripper, make_camera_link(cfg.camera_host), cal)


def _authorized(cfg: StationConfig, presented: str | None) -> bool:
    expected = cfg.token()
    if not expected:
        return cfg.simulation and cfg.server.allow_unauthenticated_sim
    return bool(presented) and hmac.compare_digest(presented.encode(), expected.encode())


def _bearer(value: str | None) -> str | None:
    if value and value.lower().startswith("bearer "):
        return value[7:].strip()
    return None


def create_app(cfg: StationConfig, controller: StationController | None = None) -> Starlette:
    ctl = controller or build_controller(cfg)

    @asynccontextmanager
    async def lifespan(app):
        if not cfg.token() and not (cfg.simulation and cfg.server.allow_unauthenticated_sim):
            log.error("no API token configured (%s); all clients will be rejected", cfg.server.token_env)
        await ctl.start()
        try:
            yield
        finally:
            await ctl.close()

    async def healthz(request: Request):
        # Liveness only; no device details without authentication.
        return JSONResponse({"ok": True, "protocol": PROTOCOL_VERSION, "role": "control"})

    def _denied(request: Request) -> JSONResponse | None:
        if _authorized(cfg, _bearer(request.headers.get("authorization"))):
            return None
        return JSONResponse({"detail": "unauthorized"}, status_code=401)

    async def status(request: Request):
        return _denied(request) or JSONResponse(ctl.telemetry())

    async def health(request: Request):
        if denied := _denied(request):
            return denied
        h = ctl.health()
        return JSONResponse({"state": ctl.station_state(), "health": h},
                            status_code=200 if h["motor_controller"]["ok"] else 503)

    async def ws(socket: WebSocket):
        await socket.accept()
        session = None
        sender: asyncio.Task | None = None
        try:
            authorized = _authorized(cfg, _bearer(socket.headers.get("authorization")))
            first = json.loads(await asyncio.wait_for(socket.receive_text(), 5))
            if first.get("type") != "station.connect":
                await socket.close(4400, "expected station.connect")
                return
            if first.get("v") != PROTOCOL_VERSION:
                await socket.send_text(json.dumps({"v": PROTOCOL_VERSION, "type": "station.error",
                                                   "error": "PROTOCOL_VERSION"}))
                await socket.close(4426, "protocol version")
                return
            if not authorized:
                authorized = _authorized(cfg, first.get("token"))
            if not authorized:
                log.warning("rejected unauthenticated client", extra={"event": "auth_fail"})
                await socket.send_text(json.dumps({"v": PROTOCOL_VERSION, "type": "station.error",
                                                   "error": "UNAUTHORIZED"}))
                await socket.close(4401, "unauthorized")
                return
            session = ctl.open_session(str(first.get("operator", "")))
            await socket.send_text(json.dumps({
                "v": PROTOCOL_VERSION, "type": "station.welcome", "ref": first.get("id"),
                "session_id": session.session_id, "server_version": __version__,
                "simulation": cfg.simulation,
                "timeouts_ms": {"command": cfg.teleop.command_timeout_ms,
                                "heartbeat": cfg.teleop.heartbeat_timeout_ms,
                                "lease": cfg.teleop.lease_timeout_ms},
            }))
            sid = session.session_id

            async def push():
                period = 1.0 / cfg.server.telemetry_hz
                seq = 0
                while True:
                    seq += 1
                    t = ctl.telemetry(sid)
                    t["seq"] = seq
                    await socket.send_text(json.dumps(t))
                    await asyncio.sleep(period)

            sender = asyncio.create_task(push())
            while True:
                text = await socket.receive_text()
                if len(text) > 4096:
                    continue
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if not isinstance(msg, dict) or msg.get("v") != PROTOCOL_VERSION:
                    continue
                ack = await ctl.handle(sid, msg)
                if msg.get("type") not in ("station.heartbeat", "station.set_velocity") or not ack.get("ok"):
                    await socket.send_text(json.dumps({"v": PROTOCOL_VERSION, "type": "ack",
                                                       "ref": msg.get("id"), "for": msg.get("type"), **ack}))
        except (WebSocketDisconnect, asyncio.TimeoutError, ValueError, RuntimeError):
            pass
        finally:
            if sender:
                sender.cancel()
            if session:
                await ctl.close_session(session.session_id)

    app = Starlette(routes=[Route("/healthz", healthz), Route("/api/v1/status", status),
                            Route("/api/v1/health", health), WebSocketRoute("/api/v1/ws", ws)],
                    lifespan=lifespan)
    app.state.controller = ctl
    return app
