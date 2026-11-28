from dataclasses import dataclass, asdict
from typing import Any, Dict


@dataclass
class Location:
    lat: float
    lon: float
    alt_m: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MissionSummary:
    mission_id: str
    step: int
    total_steps: int
    status: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Status:
    mode: str
    battery_pct: float
    link: str
    in_air: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
