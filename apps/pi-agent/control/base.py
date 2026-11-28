from typing import Any, Dict


class ControlInterface:
    def send_command(self, name: str, payload: Dict[str, Any]) -> bool:
        raise NotImplementedError

    def link_status(self) -> str:
        return "unknown"
