import json
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class MissionStep:
    type: str
    lat: float | None = None
    lon: float | None = None
    alt_m: float | None = None
    count: int | None = None


@dataclass
class Mission:
    mission_id: str
    name: str
    steps: List[MissionStep]
    current_index: int = 0
    photos_taken: int = 0
    status: str = "idle"

    def current_step(self) -> Optional[MissionStep]:
        if self.current_index >= len(self.steps):
            return None
        return self.steps[self.current_index]

    def advance(self) -> None:
        self.current_index += 1
        if self.current_index >= len(self.steps):
            self.status = "complete"


def load_mission(path: str) -> Mission:
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    steps = [MissionStep(**step) for step in payload.get("steps", [])]
    return Mission(
        mission_id=payload.get("mission_id", "unknown"),
        name=payload.get("name", "unnamed"),
        steps=steps,
    )
