# Pi Agent

Legacy simulation/future vehicle experiment, excluded from the current local
view-only VR MVP. It does not provide working Mini 4K flight control or autonomy.
The physical DJI controller is the sole flight interface in the MVP.

This is the on-board control loop scaffold for AlterEgoDrone. It handles:
- Mission execution and mode switching.
- Telemetry publication.
- MQTT command intake.

## Run (simulated)
- `python apps/pi-agent/main.py --mode mission --mission apps/pi-agent/sample_mission.json`

## Switch to MQTT
1) Install `paho-mqtt` on the Pi.
2) Set broker settings in `apps/pi-agent/config.py`.
3) Run with `--transport mqtt`.

## Telemetry filtering
If the Mobile SDK bridge publishes location/status, run:
- `python apps/pi-agent/main.py --telemetry mission,vision,maintenance,temperature`

## Control bridge (Mobile SDK)
1) Implement a phone or relay service that accepts HTTP commands (see `docs/control-bridge.md`).
2) Set `control_bridge_url` and token in `apps/pi-agent/config.py`.
3) Run with `--control http_bridge`.

## Integration points
- Replace navigation and control stubs in `apps/pi-agent/agent.py`.
- Implement real vision in `apps/pi-agent/vision.py`.
