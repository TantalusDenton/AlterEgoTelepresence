from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class GripperState:
    connected: bool = False
    attached: bool = True          # False after an Arduino reset until the first command
    firmware: str = ""
    position: float = 0.0          # 0 = fully open, 1 = fully closed (calibrated servo limits)
    target: float = 0.0
    moving: bool = False
    force_n: float | None = None   # along the load cell's calibrated axis
    force_raw: int | None = None
    force_saturated: bool = False
    force_healthy: bool = False
    force_calibrated: bool = False
    fault: str = ""                # "", HOST_TIMEOUT, STALL, OVERCURRENT, HX711, ...
    age_s: float = 1e9             # since the last status frame
    message: str = ""

    @property
    def opening_pct(self) -> float | None:
        if not self.attached:
            return None            # servo limp: jaw position unknown
        return round((1.0 - self.position) * 100.0, 1)

    @property
    def healthy(self) -> bool:
        return self.connected and self.fault in ("", "HOST_TIMEOUT") and self.age_s < 1.5


class GripperBackend(ABC):
    state: GripperState

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    @abstractmethod
    async def refresh(self) -> GripperState: ...

    @abstractmethod
    async def set_grip(self, closed: float) -> None: ...

    @abstractmethod
    async def stop(self) -> None:
        """Freeze at the current position (do not drop a held object)."""

    @abstractmethod
    async def release(self) -> None: ...

    @abstractmethod
    async def calibrate_zero(self) -> None: ...

    async def clear_fault(self) -> None:
        pass
