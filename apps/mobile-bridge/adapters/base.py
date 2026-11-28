from typing import Any, Dict


class Adapter:
    def __init__(self) -> None:
        self.telemetry = None

    def attach_telemetry(self, publisher) -> None:
        self.telemetry = publisher

    def send_command(self, name: str, payload: Dict[str, Any]) -> bool:
        raise NotImplementedError
