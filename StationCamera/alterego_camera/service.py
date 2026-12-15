"""Camera host HTTP API: stream health for the control host (Pi 2) and operators.

Video never passes through this service: go2rtc serves RTSP to the VR PC. This
service only polls go2rtc (or the simulated source) and reports honest health.

    GET /healthz        liveness, no authentication, no device details
    GET /api/v1/camera  stream status (bearer token)
    GET /api/v1/health  same, 200 when every stream is LIVE else 503 (bearer token)
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hmac
import logging
import time

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import API_VERSION, __version__
from .config import CameraHostConfig
from .sources import CameraAdapter, CameraStatus, make_sources

log = logging.getLogger("alterego_camera.service")


class CameraMonitor:
    """Polls every source on its own task and keeps the latest status."""

    def __init__(self, cfg: CameraHostConfig, sources: list[CameraAdapter], clock=time.monotonic):
        self.cfg, self.sources, self.clock = cfg, sources, clock
        self.statuses: list[CameraStatus] = [
            CameraStatus(kind=s.kind, label="", state="STARTING") for s in sources]
        self.polled_at = 0.0
        self._task: asyncio.Task | None = None

    async def poll_once(self) -> None:
        out = []
        for src in self.sources:
            try:
                out.append(await src.refresh())
            except Exception as exc:  # noqa: BLE001 - a broken source is reported, never raised
                out.append(CameraStatus(kind=src.kind, label="", state="UNAVAILABLE", message=str(exc)))
        self.statuses, self.polled_at = out, self.clock()

    async def _loop(self) -> None:
        while True:
            await self.poll_once()
            await asyncio.sleep(max(0.2, self.cfg.camera.poll_s))

    async def start(self) -> None:
        await self.poll_once()
        self._task = asyncio.create_task(self._loop(), name="camera-poll")

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        for src in self.sources:
            await src.close()

    def report(self) -> dict:
        c = self.cfg.camera
        streams = [s.to_dict() for s in self.statuses]
        live = bool(streams) and all(s["live"] for s in streams)
        primary = streams[0] if streams else {}
        state = "LIVE" if live else next((s["state"] for s in streams if not s["live"]), "UNAVAILABLE")
        return {
            "v": API_VERSION,
            "type": "camera.status",
            "host_version": __version__,
            "simulation": self.cfg.simulation,
            "live": live,
            "state": state,
            "kind": c.kind if not self.cfg.simulation else "sim",
            "label": primary.get("label", ""),
            "simulated": any(s["simulated"] for s in streams),
            "layout": c.layout,
            "encoder": c.encoder,
            "rtsp_port": self.cfg.go2rtc.rtsp_port,
            "message": "; ".join(s["message"] for s in streams if s["message"]),
            "poll_age_s": round(self.clock() - self.polled_at, 3) if self.polled_at else None,
            "streams": streams,
        }


def _authorized(cfg: CameraHostConfig, request: Request) -> bool:
    expected = cfg.token()
    if not expected:
        return cfg.simulation and cfg.server.allow_unauthenticated_sim
    header = request.headers.get("authorization", "")
    presented = header[7:].strip() if header.lower().startswith("bearer ") else ""
    return bool(presented) and hmac.compare_digest(presented.encode(), expected.encode())


def create_app(cfg: CameraHostConfig, monitor: CameraMonitor | None = None) -> Starlette:
    mon = monitor or CameraMonitor(cfg, make_sources(cfg))

    @asynccontextmanager
    async def lifespan(app):
        if not cfg.token() and not (cfg.simulation and cfg.server.allow_unauthenticated_sim):
            log.error("no API token configured (%s); all clients will be rejected", cfg.server.token_env)
        await mon.start()
        try:
            yield
        finally:
            await mon.close()

    async def healthz(request: Request):
        return JSONResponse({"ok": True, "api": API_VERSION, "role": "camera"})

    async def camera(request: Request):
        if not _authorized(cfg, request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return JSONResponse(mon.report())

    async def health(request: Request):
        if not _authorized(cfg, request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        rep = mon.report()
        return JSONResponse(rep, status_code=200 if rep["live"] else 503)

    app = Starlette(routes=[Route("/healthz", healthz), Route("/api/v1/camera", camera),
                            Route("/api/v1/health", health)], lifespan=lifespan)
    app.state.monitor = mon
    return app
