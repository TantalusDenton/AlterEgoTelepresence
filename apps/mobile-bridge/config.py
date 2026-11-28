from dataclasses import dataclass


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8088
    auth_token: str = ""
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_prefix: str = "alterego"
    telemetry_interval_s: float = 1.0


def default_settings() -> Settings:
    return Settings()
