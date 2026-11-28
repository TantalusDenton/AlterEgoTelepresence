from dataclasses import dataclass, replace
from threading import Lock


@dataclass
class DroneState:
    lat: float
    lon: float
    alt_m: float
    speed_mps: float
    battery_pct: float
    in_air: bool
    mode: str


class StateStore:
    def __init__(self, state: DroneState) -> None:
        self._state = state
        self._lock = Lock()

    def snapshot(self) -> DroneState:
        with self._lock:
            return replace(self._state)

    def update(self, updater) -> None:
        with self._lock:
            updater(self._state)
