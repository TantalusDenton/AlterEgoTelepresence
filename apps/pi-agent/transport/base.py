from typing import Any, Dict, List, Tuple


class Transport:
    def publish(self, topic: str, payload: Dict[str, Any]) -> None:
        raise NotImplementedError

    def poll_commands(self) -> List[Tuple[str, Dict[str, Any]]]:
        return []

    def close(self) -> None:
        return None
