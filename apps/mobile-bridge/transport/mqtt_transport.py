import json
from typing import Dict

from transport.base import Transport

try:
    import paho.mqtt.client as mqtt
except Exception:  # pragma: no cover - optional dependency
    mqtt = None


class MqttTransport(Transport):
    def __init__(self, host: str, port: int) -> None:
        if mqtt is None:
            raise RuntimeError("paho-mqtt is required for mqtt transport")
        self._client = mqtt.Client()
        self._client.connect(host, port, keepalive=30)

    def publish(self, topic: str, payload: Dict[str, Any]) -> None:
        self._client.publish(topic, json.dumps(payload))

    def close(self) -> None:
        self._client.disconnect()
