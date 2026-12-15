"""Camera host configuration (TOML, see deploy/camera.toml.example).

Secrets come from environment variables (camera.env), never from the TOML file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import tomllib


class ConfigError(ValueError):
    pass


KINDS = {"sim", "v4l2", "ring"}
ENCODERS = {"software", "vaapi", "nvenc", "v4l2m2m", "passthrough"}
LAYOUTS = {"mono", "stereo_pair"}


@dataclass
class ServerConfig:
    # Bind to this PC's address on the wired link to the Pi 2 (the control host polls
    # /api/v1/camera there). Never 0.0.0.0 on a public interface.
    host: str = "127.0.0.1"
    port: int = 8780
    token_env: str = "ALTEREGO_CAMERA_TOKEN"
    allow_unauthenticated_sim: bool = False
    log_level: str = "INFO"


@dataclass
class Go2rtcConfig:
    url: str = "http://127.0.0.1:1984"   # go2rtc API, local only
    rtsp_port: int = 8554                # RTSP is what the VR PC pulls (over Tailscale)


@dataclass
class CameraConfig:
    kind: str = "sim"                    # sim | v4l2 | ring
    stream: str = "station_cam"          # go2rtc stream name (mono, or the left eye of a pair)
    layout: str = "mono"                 # mono | stereo_pair (two streams, <stream>_left/_right)
    encoder: str = "software"            # software | vaapi | nvenc | v4l2m2m | passthrough
    width: int = 1280
    height: int = 720
    fps: int = 30
    input_format: str = "mjpeg"          # V4L2 input pixel format (mjpeg is what most webcams do at 720p30)
    device_env: str = "ALTEREGO_V4L2_DEVICE"
    right_device_env: str = "ALTEREGO_V4L2_DEVICE_RIGHT"
    label: str = ""
    stale_s: float = 3.0
    poll_s: float = 1.0


@dataclass
class CameraHostConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    go2rtc: Go2rtcConfig = field(default_factory=Go2rtcConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    simulation: bool = False

    def stream_names(self) -> list[str]:
        base = self.camera.stream
        return [base] if self.camera.layout == "mono" else [f"{base}_left", f"{base}_right"]

    def token(self) -> str:
        return os.environ.get(self.server.token_env, "")

    def validate(self) -> "CameraHostConfig":
        c = self.camera
        if c.kind not in KINDS:
            raise ConfigError(f"camera.kind must be one of {sorted(KINDS)}")
        if c.encoder not in ENCODERS:
            raise ConfigError(f"camera.encoder must be one of {sorted(ENCODERS)}")
        if c.layout not in LAYOUTS:
            raise ConfigError(f"camera.layout must be one of {sorted(LAYOUTS)}")
        if c.kind == "ring" and c.layout != "mono":
            raise ConfigError("a Ring doorbell is a single camera; use layout = mono")
        if c.kind == "ring" and c.encoder != "passthrough":
            raise ConfigError("Ring video arrives as H.264 already; use encoder = passthrough")
        if not c.stream.replace("_", "").isalnum():
            raise ConfigError("camera.stream must be letters, digits and underscores")
        if not (0 < c.width <= 4096 and 0 < c.height <= 4096 and 0 < c.fps <= 120):
            raise ConfigError("camera size or fps out of range")
        if not self.simulation and self.server.allow_unauthenticated_sim:
            raise ConfigError("allow_unauthenticated_sim is only allowed in simulation")
        return self

    @classmethod
    def simulated(cls) -> "CameraHostConfig":
        return cls(simulation=True).validate()

    @classmethod
    def load(cls, path: str | Path) -> "CameraHostConfig":
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        cfg = cls()
        sections = {"server": cfg.server, "go2rtc": cfg.go2rtc, "camera": cfg.camera}
        for key, value in data.items():
            if key in sections:
                if not isinstance(value, dict):
                    raise ConfigError(f"[{key}] must be a table")
                for k, v in value.items():
                    if not hasattr(sections[key], k):
                        raise ConfigError(f"unknown setting {key}.{k}")
                    setattr(sections[key], k, v)
            elif key == "simulation":
                cfg.simulation = bool(value)
            else:
                raise ConfigError(f"unknown setting {key}")
        return cfg.validate()


_HW = {"vaapi": "#hardware=vaapi", "nvenc": "#hardware=cuda", "v4l2m2m": "#hardware=v4l2m2m",
       "software": "", "passthrough": ""}


def go2rtc_sources(cfg: CameraHostConfig) -> dict[str, str]:
    """go2rtc producer string per stream for this configuration.

    ``encoder`` picks go2rtc's ffmpeg hardware option: VAAPI (Intel/AMD iGPU), NVENC
    (NVIDIA, go2rtc calls it cuda) or V4L2 M2M. ``passthrough`` copies an H.264
    stream the camera already produces.
    """
    c = cfg.camera
    names = cfg.stream_names()
    if cfg.simulation or c.kind == "sim":
        return {n: f"ffmpeg:virtual?video=testsrc&size={c.height}#video=h264" for n in names}
    if c.kind == "ring":
        return {names[0]: "ring:?device_id=${RING_DEVICE_ID}&refresh_token=${RING_REFRESH_TOKEN}"}
    out = {}
    for name, env in zip(names, (c.device_env, c.right_device_env)):
        src = (f"ffmpeg:device?video=${{{env}}}&input_format={c.input_format}"
               f"&video_size={c.width}x{c.height}&framerate={c.fps}")
        out[name] = src + ("#video=copy" if c.encoder == "passthrough" else "#video=h264" + _HW[c.encoder])
    return out
