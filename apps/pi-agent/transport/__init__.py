from config import Settings
from transport.base import Transport
from transport.mqtt_transport import MqttTransport
from transport.stdout_transport import StdoutTransport


def get_transport(kind: str, settings: Settings) -> Transport:
    if kind == "mqtt":
        return MqttTransport(settings.mqtt_host, settings.mqtt_port, settings.mqtt_prefix)
    return StdoutTransport()
