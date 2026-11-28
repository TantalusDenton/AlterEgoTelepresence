import json
import time
from typing import Any, Dict, List, Tuple

from transport.base import Transport


class StdoutTransport(Transport):
    def publish(self, topic: str, payload: Dict[str, Any]) -> None:
        envelope = {"ts": time.time(), "topic": topic, "payload": payload}
        print(json.dumps(envelope))

    def poll_commands(self) -> List[Tuple[str, Dict[str, Any]]]:
        return []
