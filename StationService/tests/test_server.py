"""WebSocket API end to end with the simulated backend (FastAPI TestClient)."""
import time

from fastapi.testclient import TestClient
import pytest

from alterego_station.config import StationConfig
from alterego_station.server import create_app

TOKEN = "test-token-not-a-secret"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ALTEREGO_STATION_TOKEN", TOKEN)
    cfg = StationConfig.simulated()
    cfg.teleop.lease_timeout_ms = 3000
    app = create_app(cfg)
    app.state.controller.motion.homing_s = 0.2
    with TestClient(app) as c:
        yield c


class connect:
    """Context manager: open the socket and send station.connect."""

    def __init__(self, client, token=TOKEN, header=True):
        headers = {"Authorization": f"Bearer {token}"} if header else {}
        self.ws = client.websocket_connect("/api/v1/ws", headers=headers)
        self.token, self.header = token, header

    def __enter__(self):
        sock = self.ws.__enter__()
        sock.send_json({"v": 1, "type": "station.connect", "id": "c0", "operator": "test",
                        **({} if self.header else {"token": self.token})})
        return sock

    def __exit__(self, *exc):
        try:
            self.ws.__exit__(*exc)
        except Exception:
            pass
        return False


def recv_type(sock, wanted, limit=200):
    for _ in range(limit):
        msg = sock.receive_json()
        if msg.get("type") == wanted or (wanted == "ack" and msg.get("type") == "ack"):
            return msg
    raise AssertionError(f"no {wanted}")


def test_health_is_public_but_status_requires_token(client):
    assert client.get("/healthz").json()["ok"]
    assert client.get("/api/v1/status").status_code == 401
    r = client.get("/api/v1/status", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200 and r.json()["type"] == "station.telemetry"


def test_rejects_bad_token(client):
    with connect(client, token="wrong") as sock:
        msg = sock.receive_json()
        assert msg["error"] == "UNAUTHORIZED"


def test_full_session_acquire_home_move_release(client):
    with connect(client, header=False) as sock:        # token in the connect message also works
        welcome = recv_type(sock, "station.welcome")
        assert welcome["session_id"] and welcome["timeouts_ms"]["command"] <= 300
        tel = recv_type(sock, "station.telemetry")
        assert tel["state"] in ("ONLINE", "CAMERA_UNAVAILABLE") and tel["camera"]["simulated"]
        assert tel["capabilities"]["six_dof"] is False and tel["capabilities"]["wrist_rotation"] is False
        sock.send_json({"v": 1, "type": "station.acquire_control", "id": "a1"})
        ack = recv_type(sock, "ack")
        assert ack["ok"] and ack["for"] == "station.acquire_control"
        lease = ack["lease_id"]
        sock.send_json({"v": 1, "type": "station.home", "id": "h1", "lease_id": lease, "confirm_clear": True})
        assert recv_type(sock, "ack")["ok"]
        deadline = time.time() + 5
        while time.time() < deadline:
            tel = recv_type(sock, "station.telemetry")
            if tel["homed_axes"] == "xyz":
                break
        assert tel["homed_axes"] == "xyz"
        x0 = tel["position"]["machine"][0]
        seq = 10
        for _ in range(25):
            seq += 1
            sock.send_json({"v": 1, "type": "station.set_velocity", "seq": seq, "lease_id": lease,
                            "vx": 1.0, "vy": 0, "vz": 0, "deadman": True, "ttl_ms": 200,
                            "video_fresh": True, "video_age_ms": 30})
            time.sleep(0.04)
        # Telemetry is queued at 15 Hz; scan what arrived for the furthest position.
        best, gates = x0, set()
        for _ in range(60):
            tel = recv_type(sock, "station.telemetry")
            best = max(best, tel["position"]["machine"][0])
            gates.update(tel["gate"])
            if best > x0 + 1.0:
                break
        assert best > x0 + 1.0, gates
        assert tel["lease"]["mine"]
        sock.send_json({"v": 1, "type": "station.release_control", "id": "r1"})
        assert recv_type(sock, "ack")["ok"]


def test_disconnect_releases_lease_for_next_operator(client):
    with connect(client) as sock:
        recv_type(sock, "station.welcome")
        sock.send_json({"v": 1, "type": "station.acquire_control", "id": "a1"})
        assert recv_type(sock, "ack")["ok"]
    time.sleep(0.2)
    with connect(client) as sock2:
        recv_type(sock2, "station.welcome")
        sock2.send_json({"v": 1, "type": "station.acquire_control", "id": "a2"})
        assert recv_type(sock2, "ack")["ok"]


def test_protocol_version_mismatch(client):
    with client.websocket_connect("/api/v1/ws", headers={"Authorization": f"Bearer {TOKEN}"}) as sock:
        sock.send_json({"v": 99, "type": "station.connect"})
        assert sock.receive_json()["error"] == "PROTOCOL_VERSION"
