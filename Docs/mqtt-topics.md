# MQTT Topics

Legacy experiment only. The local VR MVP does not connect to MQTT or publish
commands. These topics do not establish Mini 4K SDK/control support. See
[the current architecture](ARCHITECTURE.md).

Base prefix: `alterego/`

Note: When using the Mobile SDK bridge, location/status topics should come from
the bridge while mission/vision summaries remain from the Pi agent.

## Commands (client -> drone)
- `alterego/command/mode`
  - `{ "mode": "manual|mission|service|dock" }`
- `alterego/command/takeoff`
  - `{ "arm": true }`
- `alterego/command/land`
  - `{ "reason": "manual|low_battery|service" }`
- `alterego/command/hold`
  - `{ "duration_s": 10 }`
- `alterego/command/goto`
  - `{ "lat": 37.4219, "lon": -122.0840, "alt_m": 25 }`
- `alterego/command/velocity`
  - `{ "vx": 0.2, "vy": -0.1, "vz": 0.0, "yaw_rate": 0.1 }`
- `alterego/command/mission/start`
  - `{ "mission_id": "sample-001" }`
- `alterego/command/mission/cancel`
  - `{ "mission_id": "sample-001" }`

## Telemetry (drone -> client)
- `alterego/telemetry/location`
  - `{ "lat": 37.4219, "lon": -122.0840, "alt_m": 12.0, "speed_mps": 2.1 }`
- `alterego/telemetry/temperature`
  - `{ "c": 43.5, "source": "pi_cpu" }`
- `alterego/telemetry/maintenance`
  - `{ "flight_hours": 12.7, "due": false, "next_service_in_h": 37.3 }`
- `alterego/telemetry/vision/objects`
  - `{ "items": [ { "label": "tree", "confidence": 0.78 } ] }`
- `alterego/telemetry/mission/summary`
  - `{ "mission_id": "sample-001", "step": 2, "total_steps": 4, "status": "running" }`
- `alterego/telemetry/status`
  - `{ "mode": "mission", "battery_pct": 62, "link": "ok" }`
