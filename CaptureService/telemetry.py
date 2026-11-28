from dataclasses import dataclass, asdict
from typing import Protocol


@dataclass
class VehicleTelemetry:
    battery_pct: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    recording: bool | None = None
    simulated: bool = False


class VehicleAdapter(Protocol):
    def connect(self) -> bool: ...
    def disconnect(self) -> None: ...
    def is_connected(self) -> bool: ...
    def get_telemetry(self) -> VehicleTelemetry: ...


class TelemetryProvider:
    def __init__(self, mock=False):
        self.mock = mock

    def get_telemetry(self):
        # This screen-mirroring adapter has NO telemetry extraction or command capability.
        if self.mock:
            return asdict(VehicleTelemetry(75.0, 0.0, 0.0, False, True))
        return asdict(VehicleTelemetry())


class DjiMini4KAdapter:
    capabilities = frozenset({"screen_video"})

    def __init__(self, connection):
        self.connection, self.connected = connection, False

    def connect(self):
        self.connection.select()
        self.connected = True
        return True

    def disconnect(self):
        self.connected = False

    def is_connected(self):
        try:
            return self.connected and bool(self.connection.select())
        except RuntimeError:
            return False

    def get_telemetry(self):
        return VehicleTelemetry()
