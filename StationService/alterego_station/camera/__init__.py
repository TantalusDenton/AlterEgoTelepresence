"""Camera adapters. Video itself is served by go2rtc (RTSP :8554/<stream>);
these adapters own health, freshness and honest labelling."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
import logging
import os
import time

import httpx

log = logging.getLogger(__name__)


@dataclass
class CameraStatus:
    kind: str                     # ring | v4l2 | sim
    label: str
    state: str = "UNAVAILABLE"    # LIVE | IDLE | STARTING | EXPIRED | UNAVAILABLE
    live: bool = False
    simulated: bool = False
    last_frame_age_s: float | None = None
    stream: str = ""
    rtsp_path: str = ""
    message: str = ""
    monoscopic: bool = True
    pan_tilt: bool = False        # the Ring doorbell / webcam never move physically

    def to_dict(self) -> dict:
        return asdict(self)


class CameraAdapter(ABC):
    kind = "base"

    @abstractmethod
    async def refresh(self) -> CameraStatus: ...

    async def close(self) -> None:
        pass


class SimCamera(CameraAdapter):
    """No hardware. The Windows client renders a labelled synthetic pattern."""
    kind = "sim"

    def __init__(self, stream: str = "station_cam", clock=time.monotonic):
        self.clock = clock
        self.expired = False
        self.stream = stream

    async def refresh(self) -> CameraStatus:
        if self.expired:
            return CameraStatus(kind="sim", label="SIMULATED CAMERA", state="EXPIRED", simulated=True,
                                stream=self.stream, message="simulated live-view expiry")
        return CameraStatus(kind="sim", label="SIMULATED CAMERA", state="LIVE", live=True, simulated=True,
                            last_frame_age_s=0.0, stream=self.stream, rtsp_path=f"/{self.stream}")


def _sum_bytes(node) -> int:
    total = 0
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("bytes", "recv") and isinstance(value, (int, float)):
                total += int(value)
            else:
                total += _sum_bytes(value)
    elif isinstance(node, list):
        for value in node:
            total += _sum_bytes(value)
    return total


class Go2rtcCamera(CameraAdapter):
    """Health of a go2rtc stream fed by Ring Live View or a V4L2 webcam.

    Ring Live View is cloud-mediated and on demand: go2rtc only starts it while a
    consumer (the Windows client) is connected, and Ring ends sessions after
    roughly ten minutes. A stalled producer byte counter marks the view EXPIRED.
    """

    def __init__(self, kind: str, go2rtc_url: str, stream: str, stale_s: float = 3.0,
                 label: str = "", device: str = "", transport: httpx.AsyncBaseTransport | None = None,
                 clock=time.monotonic):
        self.kind, self.stream, self.stale_s, self.device = kind, stream, stale_s, device
        self.label = label or {"ring": "RING DOORBELL (LIVE VIEW)", "v4l2": "USB WEBCAM (FALLBACK)"}.get(kind, kind)
        self.client = httpx.AsyncClient(base_url=go2rtc_url, timeout=httpx.Timeout(2.0), transport=transport)
        self.clock = clock
        self.last_bytes = -1
        self.last_change = 0.0
        self.had_frames = False

    async def close(self) -> None:
        await self.client.aclose()

    def _status(self, state: str, message: str = "", age: float | None = None) -> CameraStatus:
        return CameraStatus(kind=self.kind, label=self.label, state=state, live=state == "LIVE",
                            last_frame_age_s=age, stream=self.stream, rtsp_path=f"/{self.stream}",
                            message=message)

    async def refresh(self) -> CameraStatus:
        if self.kind == "v4l2" and self.device and not os.path.exists(self.device):
            self.last_bytes = -1
            return self._status("UNAVAILABLE", f"{self.device} not present (USB unplugged?)")
        try:
            r = await self.client.get("/api/streams", params={"src": self.stream})
            if r.status_code == 404:
                return self._status("UNAVAILABLE", f"go2rtc has no stream '{self.stream}'")
            r.raise_for_status()
            info = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            self.last_bytes = -1
            return self._status("UNAVAILABLE", f"go2rtc unreachable: {exc}")
        if isinstance(info, dict) and self.stream in info and isinstance(info[self.stream], dict):
            info = info[self.stream]
        producers = info.get("producers") or [] if isinstance(info, dict) else []
        consumers = info.get("consumers") or [] if isinstance(info, dict) else []
        now = self.clock()
        total = _sum_bytes(producers)
        if total != self.last_bytes:
            if self.last_bytes >= 0 and total > self.last_bytes:
                self.last_change = now
                self.had_frames = True
            self.last_bytes = total
        age = now - self.last_change if self.last_change else None
        if not consumers:
            # On demand: nobody watching, so Ring Live View is (correctly) not running.
            return self._status("IDLE", "no viewer connected; live view starts on demand", age)
        if age is not None and age <= self.stale_s:
            return self._status("LIVE", "", age)
        if self.had_frames:
            msg = ("Ring Live View session ended (Ring limits sessions); the client reconnect "
                   "starts a new one" if self.kind == "ring" else "no new frames")
            return self._status("EXPIRED", msg, age)
        return self._status("STARTING", "waiting for first frames from the producer", age)


def make_camera(cfg) -> CameraAdapter:
    if cfg.kind == "sim":
        return SimCamera(cfg.stream)
    device = os.environ.get("ALTEREGO_V4L2_DEVICE", "") if cfg.kind == "v4l2" else ""
    return Go2rtcCamera(cfg.kind, cfg.go2rtc_url, cfg.stream, cfg.stale_s, cfg.label, device)
