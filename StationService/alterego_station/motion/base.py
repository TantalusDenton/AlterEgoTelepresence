"""Motion backend interface and bounded segment streaming.

Velocity teleoperation is implemented as a stream of short absolute G1 segments.
A new segment is only issued while the commanded-but-unexecuted distance is below
``max_lead_s`` worth of travel. When commands stop arriving (joystick released,
dead-man released, network lost, service crash) Klipper finishes at most that
small residual and halts: there is never a long queue to replay.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import math

from ..config import Calibration, TeleopConfig
from ..coords import Vec3, clamp_machine


@dataclass
class MotionState:
    connected: bool = False
    state: str = "disconnected"      # disconnected | startup | ready | homing | shutdown | error
    message: str = ""
    homed_axes: str = ""
    position: Vec3 = (0.0, 0.0, 0.0)  # live machine position
    commanded: Vec3 = (0.0, 0.0, 0.0)
    moving: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def homed(self) -> bool:
        return all(a in self.homed_axes for a in "xyz")

    @property
    def healthy(self) -> bool:
        return self.connected and self.state in ("ready", "homing")


def _norm(v) -> float:
    return math.sqrt(sum(c * c for c in v))


def plan_segment(commanded: Vec3, live: Vec3, velocity: Vec3, cfg: TeleopConfig,
                 cal: Calibration) -> tuple[Vec3, float] | None:
    """Return (target, feed_mm_s) for the next segment, or None to send nothing."""
    speed = _norm(velocity)
    if speed < 1e-3:
        return None
    lead_mm = _norm(tuple(c - l for c, l in zip(commanded, live)))
    if lead_mm / speed > cfg.max_lead_s:
        return None
    # Clamp only the axes being commanded: an axis at rest is never moved implicitly.
    clamped = clamp_machine(tuple(c + v * cfg.segment_s for c, v in zip(commanded, velocity)), cal)
    target = tuple(t if abs(v) > 1e-9 else c for t, v, c in zip(clamped, velocity, commanded))
    # Never step an axis the wrong way when clamping from outside the envelope.
    target = tuple(c if v * (t - c) < 0 else t for t, v, c in zip(target, velocity, commanded))
    if _norm(tuple(t - c for t, c in zip(target, commanded))) < 0.005:
        return None
    return target, speed


class MotionBackend(ABC):
    def __init__(self, teleop: TeleopConfig):
        self.teleop = teleop
        self.state = MotionState()

    async def start(self) -> None:
        pass

    async def close(self) -> None:
        pass

    @abstractmethod
    async def refresh(self) -> MotionState: ...

    @abstractmethod
    async def home(self) -> None: ...

    @abstractmethod
    async def stream_velocity(self, velocity: Vec3, cal: Calibration) -> None:
        """Issue at most one bounded segment for this control tick."""

    @abstractmethod
    async def stop(self) -> None:
        """Stop issuing motion. Residual motion is bounded by max_lead_s."""

    @abstractmethod
    async def emergency_stop(self) -> None: ...

    @abstractmethod
    async def reset_after_estop(self) -> None:
        """Clear a Klipper shutdown. Homing is lost and must be repeated."""
