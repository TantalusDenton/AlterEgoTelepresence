from typing import Any, Dict

from control.base import ControlInterface


class SimControl(ControlInterface):
    def send_command(self, name: str, payload: Dict[str, Any]) -> bool:
        return True

    def link_status(self) -> str:
        return "sim"
