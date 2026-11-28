import argparse
import time
from typing import Any, Dict, Optional

from agent import Agent
from config import default_settings
from control import get_control
from missions import Mission, load_mission
from transport import get_transport


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AlterEgoDrone Pi agent")
    parser.add_argument("--mode", default="manual", choices=["manual", "mission", "service", "dock"])
    parser.add_argument("--control", default="sim", choices=["sim", "http_bridge"])
    parser.add_argument("--transport", default="stdout", choices=["stdout", "mqtt"])
    parser.add_argument("--mission", default=None, help="Path to a mission JSON file")
    parser.add_argument("--rate", type=float, default=2.0, help="Telemetry rate (Hz)")
    parser.add_argument(
        "--telemetry",
        default="all",
        help="Telemetry sections to publish (all or comma list: location,temperature,maintenance,vision,mission,status)",
    )
    return parser.parse_args()


def topic(prefix: str, suffix: str) -> str:
    return f"{prefix}/{suffix}"


def command_from_message(prefix: str, topic_name: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    command_prefix = f"{prefix}/command/"
    if not topic_name.startswith(command_prefix):
        return None
    name = topic_name[len(command_prefix):]
    return {"name": name, "args": payload}


def parse_telemetry(value: str) -> set[str] | None:
    if value.strip().lower() == "all":
        return None
    items = {item.strip().lower() for item in value.split(",") if item.strip()}
    return items or None


def publish_telemetry(
    transport,
    prefix: str,
    telemetry: Dict[str, Any],
    allowlist: set[str] | None,
) -> None:
    def allowed(name: str) -> bool:
        return allowlist is None or name in allowlist

    if allowed("location"):
        transport.publish(topic(prefix, "telemetry/location"), telemetry["location"])
    if allowed("temperature"):
        transport.publish(topic(prefix, "telemetry/temperature"), telemetry["temperature"])
    if allowed("maintenance"):
        transport.publish(topic(prefix, "telemetry/maintenance"), telemetry["maintenance"])
    if allowed("vision"):
        transport.publish(topic(prefix, "telemetry/vision/objects"), telemetry["vision"])
    if allowed("mission"):
        transport.publish(topic(prefix, "telemetry/mission/summary"), telemetry["mission_summary"])
    if allowed("status"):
        transport.publish(topic(prefix, "telemetry/status"), telemetry["status"])


def load_mission_from_path(path: Optional[str]) -> Optional[Mission]:
    if not path:
        return None
    return load_mission(path)


def main() -> None:
    args = parse_args()
    settings = default_settings()
    mission = load_mission_from_path(args.mission)
    control = get_control(args.control, settings)
    agent = Agent(settings, mission, control)
    agent.mode = args.mode
    transport = get_transport(args.transport, settings)
    telemetry_allowlist = parse_telemetry(args.telemetry)

    last = time.time()
    try:
        while True:
            now = time.time()
            dt = max(0.0, now - last)
            last = now

            for topic_name, payload in transport.poll_commands():
                command = command_from_message(settings.mqtt_prefix, topic_name, payload)
                if command:
                    agent.apply_command(command)

            telemetry = agent.tick(dt)
            publish_telemetry(transport, settings.mqtt_prefix, telemetry, telemetry_allowlist)

            interval = 1.0 / max(0.1, args.rate)
            time.sleep(max(0.0, interval - (time.time() - now)))
    finally:
        transport.close()


if __name__ == "__main__":
    main()
