import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict
from urllib.parse import urlparse

from adapters import get_adapter
from config import default_settings
from state import DroneState, StateStore
from telemetry import MockTelemetryLoop, TelemetryPublisher
from transport import get_transport


VALID_COMMANDS = {"takeoff", "land", "goto", "velocity", "hold"}


class Bridge:
    def __init__(self, adapter, telemetry: TelemetryPublisher, auth_token: str) -> None:
        self.adapter = adapter
        self.telemetry = telemetry
        self.auth_token = auth_token

    def authorize(self, headers) -> bool:
        if not self.auth_token:
            return True
        auth = headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return False
        return auth.split(" ", 1)[1] == self.auth_token

    def handle_command(self, name: str, payload: Dict[str, Any]) -> bool:
        return self.adapter.send_command(name, payload)


class BridgeHttpServer(ThreadingHTTPServer):
    def __init__(self, server_address, handler, bridge: Bridge) -> None:
        super().__init__(server_address, handler)
        self.bridge = bridge


class BridgeRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if not self.server.bridge.authorize(self.headers):
            self._send_json(401, {"ok": False, "error": "unauthorized"})
            return
        parsed = urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        if len(parts) != 2 or parts[0] != "command":
            self._send_json(404, {"ok": False, "error": "not_found"})
            return
        name = parts[1]
        if name not in VALID_COMMANDS:
            self._send_json(400, {"ok": False, "error": "unknown_command"})
            return
        payload, err = self._read_json()
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return
        ok = self.server.bridge.handle_command(name, payload)
        self._send_json(200 if ok else 500, {"ok": ok})

    def _read_json(self) -> tuple[Dict[str, Any], str | None]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}, None
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}, "invalid_json"
        if not isinstance(payload, dict):
            return {}, "invalid_json"
        return payload, None

    def _send_json(self, status_code: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        return None


def parse_args() -> argparse.Namespace:
    settings = default_settings()
    parser = argparse.ArgumentParser(description="AlterEgoDrone mobile bridge")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    parser.add_argument("--auth-token", default=settings.auth_token)
    parser.add_argument("--adapter", choices=["mock", "dji_stub"], default="mock")
    parser.add_argument("--transport", choices=["stdout", "mqtt"], default="stdout")
    parser.add_argument("--mqtt-host", default=settings.mqtt_host)
    parser.add_argument("--mqtt-port", type=int, default=settings.mqtt_port)
    parser.add_argument("--mqtt-prefix", default=settings.mqtt_prefix)
    parser.add_argument("--telemetry-interval", type=float, default=settings.telemetry_interval_s)
    parser.add_argument("--sim-telemetry", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = default_settings()
    settings.host = args.host
    settings.port = args.port
    settings.auth_token = args.auth_token
    settings.mqtt_host = args.mqtt_host
    settings.mqtt_port = args.mqtt_port
    settings.mqtt_prefix = args.mqtt_prefix
    settings.telemetry_interval_s = args.telemetry_interval

    state = DroneState(
        lat=37.4219,
        lon=-122.0840,
        alt_m=0.0,
        speed_mps=0.0,
        battery_pct=100.0,
        in_air=False,
        mode="manual",
    )
    store = StateStore(state)
    adapter = get_adapter(args.adapter, store)
    transport = get_transport(args.transport, settings)
    telemetry = TelemetryPublisher(transport, settings.mqtt_prefix)
    adapter.attach_telemetry(telemetry)
    bridge = Bridge(adapter, telemetry, settings.auth_token)

    loop = None
    if args.sim_telemetry:
        loop = MockTelemetryLoop(store, telemetry, settings.telemetry_interval_s)
        thread = threading.Thread(target=loop.run, daemon=True)
        thread.start()

    server = BridgeHttpServer((settings.host, settings.port), BridgeRequestHandler, bridge)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        if loop:
            loop.stop()
        transport.close()


if __name__ == "__main__":
    main()
