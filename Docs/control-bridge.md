# Legacy control bridge experiment (not part of the MVP)

The endpoints below describe an older mock experiment, not supported Mini 4K
flight commands. DJI Mini 4K SDK compatibility is not assumed or implemented.
The active MVP uses local screen capture and the physical controller only;
see [the current architecture](ARCHITECTURE.md). Future compatible vehicle
adapters require an explicit separate flight-control capability.

## HTTP API (Pi -> bridge)
Base URL is configured in `apps/pi-agent/config.py` as `control_bridge_url`.

Reference implementation: `apps/mobile-bridge/bridge_server.py`.

### POST /command/takeoff
```json
{ "arm": true, "alt_m": 10 }
```

### POST /command/land
```json
{ "reason": "manual|mission|low_battery|service" }
```

### POST /command/goto
```json
{ "lat": 37.4219, "lon": -122.0840, "alt_m": 25 }
```

### POST /command/velocity
```json
{ "vx": 0.2, "vy": -0.1, "vz": 0.0, "yaw_rate": 0.1 }
```

### POST /command/hold
```json
{ "duration_s": 10 }
```

### GET /health
```json
{ "status": "ok" }
```

## Authentication
If you set `control_bridge_token` in `apps/pi-agent/config.py`, the Pi will send:
`Authorization: Bearer <token>`.

## Telemetry
The bridge should publish DJI telemetry to MQTT so the web UI and Pi agent have
real state for a future verified compatible adapter. Legacy topics: `Docs/mqtt-topics.md`.

If the bridge publishes location/status, run the Pi agent with a reduced telemetry
set to avoid duplicate updates (for example `--telemetry mission,vision,maintenance,temperature`).

## Suggested deployment
- Phone/tablet runs DJI Mobile SDK and a lightweight bridge service.
- If the phone is behind NAT, use a cloud relay: Pi -> relay -> phone.
