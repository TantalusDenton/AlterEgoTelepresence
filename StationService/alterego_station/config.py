"""Station configuration.

Control host (Raspberry Pi 2) settings. No video settings live here: the camera
runs on a separate Linux PC (StationCamera/). Settings come from a TOML file (see deploy/station.toml.example) plus environment
variables for secrets. Calibration is a separate JSON file that can only be written
locally with ``python -m alterego_station calibrate``: the network API never
changes travel limits or tip offsets.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import tomllib


class ConfigError(ValueError):
    pass


@dataclass
class AxisLimits:
    min: float
    max: float

    def contains(self, value: float) -> bool:
        return self.min - 1e-6 <= value <= self.max + 1e-6

    def clamp(self, value: float) -> float:
        return min(self.max, max(self.min, value))


@dataclass
class Calibration:
    """Locally validated machine envelope and gripper-tip geometry.

    Machine coordinates are Klipper's toolhead coordinates (the old nozzle
    reference). The gripper tip sits at ``machine + tip_offset`` in the bed frame.
    """
    x: AxisLimits = field(default_factory=lambda: AxisLimits(0, 220))
    y: AxisLimits = field(default_factory=lambda: AxisLimits(0, 220))
    z: AxisLimits = field(default_factory=lambda: AxisLimits(5, 200))
    tip_offset: tuple[float, float, float] = (0.0, 0.0, -40.0)
    min_tip_z: float = 2.0          # tip may never go below this height above the bed
    validated: bool = False          # True only after the local commissioning procedure
    validated_by: str = ""
    validated_at: str = ""

    def validate(self) -> "Calibration":
        for name in ("x", "y", "z"):
            lim = getattr(self, name)
            if not (math.isfinite(lim.min) and math.isfinite(lim.max) and lim.min < lim.max):
                raise ConfigError(f"calibration {name} limits invalid")
            if lim.max - lim.min > 400:
                raise ConfigError(f"calibration {name} travel larger than an Ender-3 frame")
        if len(self.tip_offset) != 3 or not all(math.isfinite(v) for v in self.tip_offset):
            raise ConfigError("tip_offset must be three finite numbers")
        if self.validated and not self.validated_by:
            raise ConfigError("validated calibration must name who validated it")
        return self

    @classmethod
    def from_dict(cls, data: dict) -> "Calibration":
        try:
            return cls(
                x=AxisLimits(**data["x"]), y=AxisLimits(**data["y"]), z=AxisLimits(**data["z"]),
                tip_offset=tuple(float(v) for v in data.get("tip_offset", (0, 0, -40))),
                min_tip_z=float(data.get("min_tip_z", 2.0)),
                validated=bool(data.get("validated", False)),
                validated_by=str(data.get("validated_by", "")),
                validated_at=str(data.get("validated_at", "")),
            ).validate()
        except (KeyError, TypeError) as exc:
            raise ConfigError(f"invalid calibration: {exc}") from exc

    @classmethod
    def load(cls, path: Path) -> "Calibration":
        if not path.is_file():
            return cls()  # conservative defaults, validated=False -> commissioning mode
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def save(self, path: Path) -> None:
        self.validate()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(tmp, path)


@dataclass
class TeleopConfig:
    max_speed_mm_s: tuple[float, float, float] = (30.0, 30.0, 8.0)  # X, Y, Z
    commissioning_speed_mm_s: float = 5.0   # cap while calibration is not validated
    precision_factor: float = 0.25
    # Operator frame -> machine axis signs. +1 on Y means "stick forward" moves the
    # gripper deeper into the workspace, which drives the bed toward the operator.
    sign_x: int = 1
    sign_y: int = 1
    sign_z: int = 1
    deadzone: float = 0.12
    command_timeout_ms: int = 200    # set_velocity older than this -> stop
    heartbeat_timeout_ms: int = 600  # client heartbeat older than this -> stop
    lease_timeout_ms: int = 3000     # lease expires without heartbeats
    max_command_ttl_ms: int = 200
    segment_s: float = 0.06          # streamed motion segment length
    max_lead_s: float = 0.10         # max commanded-but-unexecuted motion
    control_hz: float = 25.0
    max_client_video_age_ms: int = 700


@dataclass
class GripperConfig:
    kind: str = "sim"                # sim | arduino
    port: str = ""                   # /dev/serial/by-id/usb-...  (never /dev/ttyUSB0)
    baud: int = 115200
    ack_timeout_s: float = 0.5
    max_force_n: float = 4.0         # firmware stops closing above this; <= rated load
    rated_load_n: float = 9.81       # 1 kg bar load cell


@dataclass
class MotionConfig:
    kind: str = "sim"                # sim | moonraker
    moonraker_url: str = "http://127.0.0.1:7125"
    moonraker_api_key_env: str = "ALTEREGO_MOONRAKER_API_KEY"
    poll_hz: float = 20.0
    homing_timeout_s: float = 120.0


@dataclass
class CameraHostConfig:
    """Optional health link to the camera host (a separate Linux PC that serves the video).

    Empty ``url`` = not monitored: the server gate then relies on the client's
    video-freshness report only. When set, the camera host can block motion
    (dead view, or no answer for ``stale_s``) but never enable it.
    """
    url: str = ""                    # e.g. http://CAMERA_LINK_IPV4:8780 over the wired link
    token_env: str = "ALTEREGO_CAMERA_TOKEN"
    poll_s: float = 1.0
    timeout_s: float = 1.0
    stale_s: float = 3.0
    # A validated alternate view (e.g. the operator standing at the machine) lets motion
    # continue while the camera host reports the primary camera unavailable.
    alternate_validated: bool = False


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"          # bind to the Tailscale IP in production
    port: int = 8765
    token_env: str = "ALTEREGO_STATION_TOKEN"
    allow_unauthenticated_sim: bool = False
    telemetry_hz: float = 15.0
    log_level: str = "INFO"


@dataclass
class StationConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    motion: MotionConfig = field(default_factory=MotionConfig)
    gripper: GripperConfig = field(default_factory=GripperConfig)
    camera_host: CameraHostConfig = field(default_factory=CameraHostConfig)
    teleop: TeleopConfig = field(default_factory=TeleopConfig)
    calibration_path: str = "/var/lib/alterego-station/calibration.json"
    simulation: bool = False

    def validate(self) -> "StationConfig":
        if self.motion.kind not in {"sim", "moonraker"}:
            raise ConfigError("motion.kind must be sim or moonraker")
        if self.gripper.kind not in {"sim", "arduino"}:
            raise ConfigError("gripper.kind must be sim or arduino")
        ch = self.camera_host
        if ch.url and not ch.url.startswith(("http://", "https://")):
            raise ConfigError("camera_host.url must be http(s)://host:port")
        if not (0 < ch.timeout_s <= 2.0 and 0 < ch.poll_s <= 5.0 and ch.timeout_s <= ch.stale_s <= 10.0):
            raise ConfigError("camera_host timing out of range (timeout <= 2 s, stale_s <= 10 s)")
        if self.gripper.kind == "arduino" and not self.gripper.port:
            raise ConfigError("gripper.port is required (use /dev/serial/by-id/...)")
        if not 0 < self.gripper.max_force_n <= self.gripper.rated_load_n:
            raise ConfigError("gripper.max_force_n must be positive and <= rated load")
        t = self.teleop
        if not 0 < t.precision_factor <= 1:
            raise ConfigError("precision_factor must be in (0, 1]")
        if any(s not in (-1, 1) for s in (t.sign_x, t.sign_y, t.sign_z)):
            raise ConfigError("axis signs must be +1 or -1")
        if any(not 0 < v <= 150 for v in t.max_speed_mm_s):
            raise ConfigError("max_speed_mm_s out of range")
        if t.command_timeout_ms > 1000 or t.heartbeat_timeout_ms > 2000:
            raise ConfigError("timeouts too long for safe teleoperation")
        if not self.simulation and self.server.allow_unauthenticated_sim:
            raise ConfigError("allow_unauthenticated_sim is only allowed in simulation")
        return self

    def token(self) -> str:
        return os.environ.get(self.server.token_env, "")

    @classmethod
    def simulated(cls) -> "StationConfig":
        cfg = cls(simulation=True)
        cfg.calibration_path = ""
        return cfg.validate()

    @classmethod
    def load(cls, path: str | Path) -> "StationConfig":
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        cfg = cls()
        sections = {"server": cfg.server, "motion": cfg.motion, "gripper": cfg.gripper,
                    "camera_host": cfg.camera_host, "teleop": cfg.teleop}
        if "camera" in data:
            raise ConfigError("[camera] moved to the camera host (StationCamera/). On the control host use "
                              "[camera_host] url = \"http://CAMERA_LINK_IPV4:8780\" (or leave it out)")
        for key, value in data.items():
            if key in sections:
                if not isinstance(value, dict):
                    raise ConfigError(f"[{key}] must be a table")
                target = sections[key]
                for k, v in value.items():
                    if not hasattr(target, k):
                        raise ConfigError(f"unknown setting {key}.{k}")
                    current = getattr(target, k)
                    setattr(target, k, tuple(v) if isinstance(current, tuple) else v)
            elif key in ("calibration_path", "simulation"):
                setattr(cfg, key, value)
            else:
                raise ConfigError(f"unknown setting {key}")
        return cfg.validate()
