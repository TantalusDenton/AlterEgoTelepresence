"""Desktop smoke test of the split Station: camera host and control host as two processes.

    .venv\\Scripts\\python.exe Tests\\station_split_smoke.py

Starts ``alterego_camera sim`` and ``alterego_station sim --camera-host ...`` on
localhost (random ports), then over the real WebSocket protocol: acquires the lease,
homes, jogs X, kills the camera host and checks that motion is blocked with
CAMERA_HOST_UNREACHABLE while E-stop still works. No hardware is touched.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "smoke-test-token-not-a-secret"
CAM_TOKEN = "smoke-camera-token-not-a-secret"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_http(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"{url} did not come up")


class Session:
    def __init__(self, url: str):
        self.ws = connect(url, additional_headers={"Authorization": f"Bearer {TOKEN}"}, open_timeout=5)
        self.n = 0
        self.lease = None
        self.send("station.connect", operator="smoke")
        assert self.wait("station.welcome")["session_id"]

    def send(self, type_: str, **kw):
        self.n += 1
        msg = {"v": 1, "type": type_, "id": f"s{self.n}", "seq": self.n, "video_fresh": True, "video_age_ms": 30}
        if self.lease:
            msg["lease_id"] = self.lease
        msg.update(kw)
        self.ws.send(json.dumps(msg))

    def wait(self, wanted: str, limit: int = 400, pred=lambda m: True) -> dict:
        for _ in range(limit):
            msg = json.loads(self.ws.recv(timeout=5))
            if msg.get("type") == wanted and pred(msg):
                return msg
        raise AssertionError(f"no {wanted}")

    def latest(self) -> dict:
        """Drain queued telemetry and return the newest."""
        last = self.wait("station.telemetry")
        while True:
            try:
                msg = json.loads(self.ws.recv(timeout=0.01))
            except TimeoutError:
                return last
            if msg.get("type") == "station.telemetry":
                last = msg

    def jog(self, seconds: float, vx: float = 1.0) -> None:
        end = time.time() + seconds
        while time.time() < end:
            self.send("station.set_velocity", vx=vx, vy=0, vz=0, deadman=True, ttl_ms=200)
            time.sleep(0.04)


def main() -> int:
    py = sys.executable
    cam_port, ctl_port = free_port(), free_port()
    env = dict(os.environ, ALTEREGO_STATION_TOKEN=TOKEN, ALTEREGO_CAMERA_TOKEN=CAM_TOKEN)
    cam = subprocess.Popen([py, "-m", "alterego_camera", "sim", "--port", str(cam_port)],
                           cwd=ROOT / "StationCamera", env=env)
    ctl = subprocess.Popen([py, "-m", "alterego_station", "sim", "--port", str(ctl_port),
                            "--camera-host", f"http://127.0.0.1:{cam_port}"], cwd=ROOT / "StationService", env=env)
    results = []
    try:
        wait_http(f"http://127.0.0.1:{cam_port}/healthz")
        wait_http(f"http://127.0.0.1:{ctl_port}/healthz")
        s = Session(f"ws://127.0.0.1:{ctl_port}/api/v1/ws")
        tel = s.wait("station.telemetry", pred=lambda m: m["camera"]["reachable"])
        cam_view = tel["camera"]
        assert cam_view["monitored"] and cam_view["live"] and cam_view["simulated"], cam_view
        results.append("control host sees camera host LIVE over HTTP (token auth)")

        s.send("station.acquire_control")
        ack = s.wait("ack", pred=lambda m: m.get("for") == "station.acquire_control")
        assert ack["ok"], ack
        s.lease = ack["lease_id"]
        s.send("station.home", confirm_clear=True)
        s.wait("station.telemetry", pred=lambda m: m["homed_axes"] == "xyz")
        x0 = s.latest()["position"]["machine"][0]
        s.jog(1.0)
        x1 = s.latest()["position"]["machine"][0]
        assert x1 > x0 + 1.0, (x0, x1)
        results.append(f"lease, homing and jog work (X {x0:.1f} -> {x1:.1f} mm)")

        cam.terminate()
        cam.wait(10)
        s.jog(4.0)                                   # past stale_s (3 s) with no camera-host answers
        tel = s.latest()
        assert "CAMERA_HOST_UNREACHABLE" in tel["gate"] and not tel["armed"], tel["gate"]
        assert tel["camera"]["state"] == "UNREACHABLE" and tel["state"] == "CAMERA_UNAVAILABLE"
        xa = tel["position"]["machine"][0]
        s.jog(1.0)
        xb = s.latest()["position"]["machine"][0]
        assert abs(xb - xa) < 0.05, (xa, xb)
        results.append("camera host killed: motion blocked (CAMERA_HOST_UNREACHABLE), position held")

        s.send("station.estop", reason="smoke")
        s.wait("station.telemetry", pred=lambda m: m["estop"]["latched"])
        results.append("E-stop latches with the camera host down")
        s.ws.close()
        for line in results:
            print("PASS", line)
        return 0
    finally:
        for p in (ctl, cam):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    raise SystemExit(main())
