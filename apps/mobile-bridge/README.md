# Mobile SDK Bridge

Legacy mock experiment, excluded from the view-only telepresence MVP.
Mini 4K DJI Mobile SDK/flight control is not supported here. The endpoints and
mock telemetry below are for simulation or future compatible vehicle adapters.

## Run (mock)
- `python apps/mobile-bridge/bridge_server.py --adapter mock --transport stdout --sim-telemetry`

## Run with MQTT
1) Install `paho-mqtt`.
2) Run:
   - `python apps/mobile-bridge/bridge_server.py --adapter mock --transport mqtt --mqtt-host localhost --mqtt-port 1883 --sim-telemetry`

## HTTP endpoints
See `Docs/control-bridge.md`.

## DJI Mobile SDK integration
- Only consider an adapter for a separately verified compatible vehicle/SDK.
- Mini 4K remains unsupported. Legacy topics: `Docs/mqtt-topics.md`.

If this bridge publishes location/status, run the Pi agent with
`--telemetry mission,vision,maintenance,temperature`.
