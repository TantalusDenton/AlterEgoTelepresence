from config import Settings
from control.base import ControlInterface
from control.http_bridge import HttpBridgeControl
from control.sim_control import SimControl


def get_control(kind: str, settings: Settings) -> ControlInterface:
    if kind == "http_bridge":
        return HttpBridgeControl(
            settings.control_bridge_url,
            settings.control_bridge_token,
            settings.control_bridge_timeout_s,
        )
    return SimControl()
