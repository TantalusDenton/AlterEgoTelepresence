from typing import Any, Dict


class Transport:
    def publish(self, topic: str, payload: Dict[str, Any]) -> None:
        raise NotImplementedError

    def close(self) -> None:
        return None
