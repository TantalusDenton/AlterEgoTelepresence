import json
import time
from typing import Dict

from transport.base import Transport


class StdoutTransport(Transport):
    def publish(self, topic: str, payload: Dict[str, Any]) -> None:
        envelope = {"ts": time.time(), "topic": topic, "payload": payload}
        print(json.dumps(envelope))
