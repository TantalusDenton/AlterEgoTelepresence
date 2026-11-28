import math
from typing import Any, Dict

from adapters.base import Adapter
from state import DroneState, StateStore


class MockAdapter(Adapter):
    def __init__(self, store: StateStore) -> None:
        super().__init__()
        self._store = store

    def send_command(self, name: str, payload: Dict[str, Any]) -> bool:
        if name == "takeoff":
            alt = float(payload.get("alt_m", 10.0))

            def updater(state: DroneState) -> None:
                state.in_air = True
                state.alt_m = max(state.alt_m, alt)

            self._store.update(updater)
            return True
        if name == "land":

            def updater(state: DroneState) -> None:
                state.alt_m = 0.0
                state.in_air = False
                state.speed_mps = 0.0

            self._store.update(updater)
            return True
        if name == "goto":
            lat = float(payload.get("lat", 0.0))
            lon = float(payload.get("lon", 0.0))
            alt_m = float(payload.get("alt_m", 0.0))

            def updater(state: DroneState) -> None:
                state.lat = lat
                state.lon = lon
                state.alt_m = max(0.0, alt_m)
                state.in_air = state.alt_m > 0.5
                state.speed_mps = 0.0

            self._store.update(updater)
            return True
        if name == "velocity":
            vx = float(payload.get("vx", 0.0))
            vy = float(payload.get("vy", 0.0))
            vz = float(payload.get("vz", 0.0))
            meters_per_deg_lat = 111_320.0

            def updater(state: DroneState) -> None:
                meters_per_deg_lon = meters_per_deg_lat * math.cos(math.radians(state.lat))
                state.lat += (vy * 1.0) / meters_per_deg_lat
                state.lon += (vx * 1.0) / meters_per_deg_lon
                state.alt_m = max(0.0, state.alt_m + vz * 1.0)
                state.in_air = state.alt_m > 0.5
                state.speed_mps = math.hypot(vx, vy)

            self._store.update(updater)
            return True
        if name == "hold":
            return True
        return False
