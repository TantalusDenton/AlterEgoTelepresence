import json
from collections import deque
from typing import Any, Deque, Dict, List, Tuple

from transport.base import Transport

try:
    import paho.mqtt.client as mqtt
except Exception:  # pragma: no cover - optional dependency
    mqtt = None


class MqttTransport(Transport):
    def __init__(self, host: str, port: int, prefix: str) -> None:
        if mqtt is None:
            raise RuntimeError("paho-mqtt is required for mqtt transport")
        self._queue: Deque[Tuple[str, Dict[str, Any]]] = deque()
        self._prefix = prefix
        self._client = mqtt.Client()
        self._client.on_message = self._on_message
        self._client.connect(host, port, keepalive=30)
        self._client.subscribe(f"{prefix}/command/#")

    def publish(self, topic: str, payload: Dict[str, Any]) -> None:
        self._client.publish(topic, json.dumps(payload))

    def poll_commands(self) -> List[Tuple[str, Dict[str, Any]]]:
        self._client.loop(timeout=0.01)
        items: List[Tuple[str, Dict[str, Any]]] = list(self._queue)
        self._queue.clear()
        return items

    def close(self) -> None:
        self._client.disconnect()

    def _on_message(self, client: Any, userdata: Any, msg: Any) -> None:
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            payload = {}
        self._queue.append((msg.topic, payload))
