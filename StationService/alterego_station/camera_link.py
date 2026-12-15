"""Optional link from the control host (Pi 2) to the camera host's health API.

No video code runs on the control host. This module only polls
``GET <camera host>/api/v1/camera`` on its own task and keeps the last answer.

Safety rules:
- The control tick only reads the cached result; it never waits on the camera host,
  so a slow or dead camera host cannot delay a stop.
- The camera host can only ever *block* motion (fail closed when it is configured
  and reports a dead view or stops answering), never enable it.
- With no camera host configured the server gate relies on the client's own
  video-freshness report alone (CLIENT_VIDEO_STALE).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time

import httpx

log = logging.getLogger("alterego_station.camera_link")


def _view(**kw) -> dict:
    base = {"kind": "", "label": "", "state": "NOT_MONITORED", "live": False, "simulated": False,
            "last_frame_age_s": None, "stream": "", "rtsp_path": "", "message": "", "monoscopic": True,
            "pan_tilt": False, "layout": "mono", "monitored": False, "reachable": False,
            "host": "", "report_age_s": None}
    base.update(kw)
    return base


class CameraLink:
    """Not monitored: the camera host is not configured on the control host."""

    monitored = False

    def __init__(self, clock=time.monotonic):
        self.clock = clock

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    def view(self, now: float | None = None) -> dict:
        return _view(message="camera host not monitored by the control host; "
                             "motion is gated on the client's video freshness")

    def block_reason(self, now: float) -> str | None:
        return None


class _Reporting(CameraLink):
    """Shared logic for links that receive camera-host reports."""

    monitored = True

    def __init__(self, host: str, stale_s: float, clock=time.monotonic):
        super().__init__(clock)
        self.host, self.stale_s = host, stale_s
        self.report: dict | None = None
        self.report_at = 0.0
        self.error = "no report yet"

    def accept(self, report: dict) -> None:
        self.report, self.report_at, self.error = report, self.clock(), ""

    def fail(self, error: str) -> None:
        self.error = error

    def _fresh(self, now: float) -> bool:
        # One missed poll is tolerated; no good report for stale_s blocks motion.
        return self.report is not None and now - self.report_at <= self.stale_s

    def view(self, now: float | None = None) -> dict:
        now = self.clock() if now is None else now
        if not self._fresh(now):
            return _view(monitored=True, host=self.host, state="UNREACHABLE",
                         message=f"camera host unreachable: {self.error or 'report too old'}",
                         report_age_s=round(now - self.report_at, 3) if self.report_at else None)
        r = self.report or {}
        primary = (r.get("streams") or [{}])[0]
        return _view(monitored=True, reachable=True, host=self.host,
                     kind=str(r.get("kind", "")), label=str(r.get("label", "")),
                     state=str(r.get("state", "UNAVAILABLE")), live=bool(r.get("live")),
                     simulated=bool(r.get("simulated")), layout=str(r.get("layout", "mono")),
                     last_frame_age_s=primary.get("last_frame_age_s"),
                     stream=str(primary.get("stream", "")), rtsp_path=str(primary.get("rtsp_path", "")),
                     monoscopic=r.get("layout", "mono") == "mono", message=str(r.get("message", "")),
                     report_age_s=round(now - self.report_at, 3))

    def block_reason(self, now: float) -> str | None:
        if not self._fresh(now):
            return "CAMERA_HOST_UNREACHABLE"
        if not (self.report or {}).get("live"):
            return "CAMERA_UNAVAILABLE"
        return None


class HttpCameraLink(_Reporting):
    """Polls the camera host over the wired link on a background task."""

    def __init__(self, url: str, token_env: str, poll_s: float = 1.0, timeout_s: float = 1.0,
                 stale_s: float = 3.0, transport: httpx.AsyncBaseTransport | None = None,
                 clock=time.monotonic):
        super().__init__(url, stale_s, clock)
        self.poll_s = poll_s
        token = os.environ.get(token_env, "")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.client = httpx.AsyncClient(base_url=url, headers=headers, transport=transport,
                                        timeout=httpx.Timeout(timeout_s))
        self._task: asyncio.Task | None = None

    async def poll_once(self) -> None:
        try:
            r = await self.client.get("/api/v1/camera")
            if r.status_code == 401:
                self.fail("camera host rejected the token (ALTEREGO_CAMERA_TOKEN)")
                return
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, dict) or data.get("type") != "camera.status":
                self.fail("unexpected reply from camera host")
                return
            self.accept(data)
        except (httpx.HTTPError, ValueError) as exc:
            self.fail(type(exc).__name__)

    async def _loop(self) -> None:
        while True:
            await self.poll_once()
            await asyncio.sleep(max(0.2, self.poll_s))

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="camera-link")

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self.client.aclose()


class StaticCameraLink(_Reporting):
    """In-process stand-in for tests: set ``live``/``expired``/``reachable`` directly."""

    def __init__(self, clock=time.monotonic, live: bool = True):
        super().__init__("sim://camera", stale_s=3.0, clock=clock)
        self.live, self.reachable = live, True

    @property
    def expired(self) -> bool:
        return not self.live

    @expired.setter
    def expired(self, value: bool) -> None:
        self.live = not value

    def _refresh(self) -> None:
        if not self.reachable:
            self.fail("simulated camera host outage")
            return
        self.accept({"type": "camera.status", "live": self.live,
                     "state": "LIVE" if self.live else "EXPIRED", "kind": "sim",
                     "label": "SIMULATED CAMERA", "simulated": True, "layout": "mono",
                     "streams": [{"stream": "station_cam", "rtsp_path": "/station_cam",
                                  "last_frame_age_s": 0.0}]})

    def view(self, now: float | None = None) -> dict:
        self._refresh()
        return super().view(now)

    def block_reason(self, now: float) -> str | None:
        self._refresh()
        return super().block_reason(now)


def make_camera_link(cfg) -> CameraLink:
    if not cfg.url:
        return CameraLink()
    return HttpCameraLink(cfg.url, cfg.token_env, cfg.poll_s, cfg.timeout_s, cfg.stale_s)
