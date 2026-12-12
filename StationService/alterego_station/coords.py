"""Coordinate frames for the converted Ender-3 (a bed-slinger).

Frames
------
machine   Klipper toolhead coordinates (X carriage, Y bed travel, Z carriage height).
          On a bed-slinger, Klipper's Y already expresses where the toolhead is
          *relative to the bed*: increasing Y moves the bed toward the front of
          the printer (toward an operator standing in front), which places the
          toolhead deeper (further back) over the bed.
bed       Object frame fixed to the moving bed. Objects resting on the bed do not
          change bed coordinates when Y moves. The gripper tip in the bed frame
          is ``machine + tip_offset``.
world     Frame fixed to the printer chassis (where a fixed camera sits). The
          carriage moves in world X/Z; the bed moves in world Y by ``-machine_y``
          (sign chosen so world +Y points away from the operator).
operator  Joystick intent: +x right, +y "away from me / deeper", +z up.

Axis-sign configuration accounts for different camera placements.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from .config import Calibration, TeleopConfig

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class Pose:
    machine: Vec3
    tip_bed: Vec3
    bed_world_y: float
    carriage_world: Vec3


def machine_to_tip_bed(machine: Vec3, cal: Calibration) -> Vec3:
    return tuple(m + o for m, o in zip(machine, cal.tip_offset))  # type: ignore[return-value]


def tip_bed_to_machine(tip: Vec3, cal: Calibration) -> Vec3:
    return tuple(t - o for t, o in zip(tip, cal.tip_offset))  # type: ignore[return-value]


def bed_world_y(machine_y: float) -> float:
    """World displacement of the bed: it moves opposite to the toolhead's bed-relative Y."""
    return -machine_y


def pose(machine: Vec3, cal: Calibration) -> Pose:
    return Pose(machine=machine, tip_bed=machine_to_tip_bed(machine, cal),
                bed_world_y=bed_world_y(machine[1]),
                carriage_world=(machine[0], 0.0, machine[2]))


def machine_in_limits(machine: Vec3, cal: Calibration) -> tuple[bool, str]:
    for value, name in zip(machine, "xyz"):
        lim = getattr(cal, name)
        if not math.isfinite(value):
            return False, f"{name} not finite"
        if not lim.contains(value):
            return False, f"{name}={value:.2f} outside [{lim.min:.2f}, {lim.max:.2f}]"
    tip_z = machine[2] + cal.tip_offset[2]
    if tip_z < cal.min_tip_z - 1e-6:
        return False, f"gripper tip z={tip_z:.2f} below minimum {cal.min_tip_z:.2f}"
    return True, ""


def effective_z_min(cal: Calibration) -> float:
    return max(cal.z.min, cal.min_tip_z - cal.tip_offset[2])


def clamp_machine(machine: Vec3, cal: Calibration) -> Vec3:
    return (cal.x.clamp(machine[0]), cal.y.clamp(machine[1]),
            min(cal.z.max, max(effective_z_min(cal), machine[2])))


def shape_axis(value: float, deadzone: float) -> float:
    """Deadzone with rescale, then a mild quadratic curve for fine control."""
    if not math.isfinite(value):
        return 0.0
    value = max(-1.0, min(1.0, value))
    mag = abs(value)
    if mag <= deadzone:
        return 0.0
    mag = (mag - deadzone) / (1.0 - deadzone)
    return math.copysign(mag * mag * 0.5 + mag * 0.5, value)


def operator_to_machine_velocity(intent: Vec3, precision: bool, cfg: TeleopConfig,
                                 calibrated: bool) -> Vec3:
    """Map normalized operator intent (-1..1) to machine velocity in mm/s."""
    signs = (cfg.sign_x, cfg.sign_y, cfg.sign_z)
    out = []
    for value, sign, vmax in zip(intent, signs, cfg.max_speed_mm_s):
        speed = vmax
        if not calibrated:
            speed = min(speed, cfg.commissioning_speed_mm_s)
        if precision:
            speed *= cfg.precision_factor
        out.append(sign * shape_axis(value, cfg.deadzone) * speed)
    return tuple(out)  # type: ignore[return-value]


def limit_velocity_at_bounds(position: Vec3, velocity: Vec3, cal: Calibration) -> Vec3:
    """Zero any velocity component that would push further past a soft limit."""
    mins = (cal.x.min, cal.y.min, effective_z_min(cal))
    maxs = (cal.x.max, cal.y.max, cal.z.max)
    out = []
    for p, v, lo, hi in zip(position, velocity, mins, maxs):
        if (v < 0 and p <= lo + 1e-3) or (v > 0 and p >= hi - 1e-3):
            v = 0.0
        out.append(v)
    return tuple(out)  # type: ignore[return-value]
