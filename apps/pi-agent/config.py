from dataclasses import dataclass
from typing import List

from state import Location


@dataclass
class Settings:
    home: Location
    nest: Location
    service_facilities: List[Location]
    low_battery_pct: float = 20.0
    maintenance_interval_h: float = 50.0
    solar_charge_pct_per_min: float = 0.2
    cruise_speed_mps: float = 3.0
    arrival_radius_m: float = 2.0
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_prefix: str = "alterego"
    control_bridge_url: str = "http://localhost:8088"
    control_bridge_token: str = ""
    control_bridge_timeout_s: float = 3.0


def default_settings() -> Settings:
    home = Location(lat=37.4219, lon=-122.0840, alt_m=0.0)
    return Settings(
        home=home,
        nest=home,
        service_facilities=[
            Location(lat=37.4222, lon=-122.0837, alt_m=0.0),
        ],
    )
