"""Camera host API: authentication, health codes, stereo layout, broken sources."""
from starlette.testclient import TestClient
import pytest

from alterego_camera.config import CameraHostConfig
from alterego_camera.service import CameraMonitor, create_app
from alterego_camera.sources import CameraAdapter, SimCamera

TOKEN = "camera-test-token-not-a-secret"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setenv("ALTEREGO_CAMERA_TOKEN", TOKEN)
    c = CameraHostConfig.simulated()
    c.camera.poll_s = 0.2
    return c


def test_healthz_public_camera_requires_token(cfg):
    with TestClient(create_app(cfg)) as client:
        hz = client.get("/healthz").json()
        assert hz["ok"] and hz["role"] == "camera" and "streams" not in hz
        assert client.get("/api/v1/camera").status_code == 401
        assert client.get("/api/v1/camera", headers={"Authorization": "Bearer wrong"}).status_code == 401
        rep = client.get("/api/v1/camera", headers=AUTH).json()
        assert rep["type"] == "camera.status" and rep["live"] and rep["simulated"]
        assert rep["streams"][0]["stream"] == "station_cam" and rep["streams"][0]["eye"] == "mono"


def test_health_503_when_view_expires(cfg):
    src = SimCamera()
    mon = CameraMonitor(cfg, [src])
    with TestClient(create_app(cfg, mon)) as client:
        assert client.get("/api/v1/health", headers=AUTH).status_code == 200
        src.expired = True
        client.portal.call(mon.poll_once)
        r = client.get("/api/v1/health", headers=AUTH)
        assert r.status_code == 503 and r.json()["state"] == "EXPIRED"


def test_stereo_pair_needs_both_eyes(cfg):
    cfg.camera.layout = "stereo_pair"
    left, right = SimCamera("station_cam_left", eye="left"), SimCamera("station_cam_right", eye="right")
    mon = CameraMonitor(cfg, [left, right])
    with TestClient(create_app(cfg, mon)) as client:
        rep = client.get("/api/v1/camera", headers=AUTH).json()
        assert rep["live"] and [s["eye"] for s in rep["streams"]] == ["left", "right"]
        assert not rep["streams"][0]["monoscopic"]
        right.expired = True
        client.portal.call(mon.poll_once)
        assert not client.get("/api/v1/camera", headers=AUTH).json()["live"]


def test_broken_source_is_reported_not_raised(cfg):
    class Broken(CameraAdapter):
        kind = "v4l2"

        async def refresh(self):
            raise RuntimeError("boom")

    with TestClient(create_app(cfg, CameraMonitor(cfg, [Broken()]))) as client:
        rep = client.get("/api/v1/camera", headers=AUTH).json()
        assert not rep["live"] and rep["state"] == "UNAVAILABLE" and "boom" in rep["message"]


def test_no_token_rejects_unless_sim_no_auth(monkeypatch):
    monkeypatch.delenv("ALTEREGO_CAMERA_TOKEN", raising=False)
    c = CameraHostConfig.simulated()
    with TestClient(create_app(c)) as client:
        assert client.get("/api/v1/camera").status_code == 401
    c.server.allow_unauthenticated_sim = True
    with TestClient(create_app(c)) as client:
        assert client.get("/api/v1/camera").status_code == 200
