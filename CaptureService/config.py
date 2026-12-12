from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class CaptureConfig:
    source: str = "synthetic"
    width: int = 1280
    height: int = 720
    fps: int = 30
    serial: str = ""
    adb: str = "adb"
    scrcpy: str = "scrcpy"
    ffmpeg: str = "ffmpeg"
    mp4: str = ""
    url: str = ""
    codec: str = "h264"
    bitrate: int = 8000000
    decoder: str = "auto"
    backend: str = "wgc"
    fly_package: str = "dji.go.v5"
    mapping: str = "AlterEgoDrone.Video.v1"
    stale_ms: int = 1000
    reconnect_s: float = 2.0
    latency_ms: int = 0
    drop_rate: float = 0.0
    mock_telemetry: bool = False

    def validate(self):
        if self.source not in {"synthetic", "mp4", "android", "stream"}:
            raise ValueError("source must be synthetic, mp4, android or stream")
        for name, lo, hi in (("width", 64, 3840), ("height", 64, 2160),
                             ("fps", 1, 120), ("stale_ms", 100, 10000),
                             ("latency_ms", 0, 5000), ("bitrate", 100000, 100000000)):
            value = getattr(self, name)
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError(f"{name} must be an integer in [{lo}, {hi}]")
        for name, lo, hi in (("drop_rate", 0, 1), ("reconnect_s", .1, 60)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f"{name} must be in [{lo}, {hi}]")
        if self.codec not in {"h264", "h265", "av1"}:
            raise ValueError("Unsupported codec")
        if self.decoder not in {"auto", "software", "d3d11va"}:
            raise ValueError("decoder must be auto, software or d3d11va")
        if self.backend != "wgc":
            raise ValueError("Only the Windows Graphics Capture backend is supported")
        if type(self.mock_telemetry) is not bool:
            raise ValueError("mock_telemetry must be a boolean")
        if self.source == "android" and self.mock_telemetry:
            raise ValueError("Mock telemetry is allowed only with simulated sources")
        if not isinstance(self.mapping, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", self.mapping):
            raise ValueError("mapping must contain 1-80 letters, digits, dots, underscores or hyphens")
        if not isinstance(self.fly_package, str) or not re.fullmatch(r"[A-Za-z0-9_.]+", self.fly_package):
            raise ValueError("Invalid Android package identifier")
        for name in ("serial", "adb", "scrcpy", "ffmpeg", "mp4", "url"):
            if not isinstance(getattr(self, name), str):
                raise ValueError(f"{name} must be a string")
        for name in ("adb", "scrcpy", "ffmpeg"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} executable cannot be empty")
        if self.source == "stream" and not re.fullmatch(r"(rtsps?|https?|srt)://[^\s@]+", self.url):
            raise ValueError("stream url must be rtsp://, rtsps://, http(s):// or srt:// without embedded credentials")
        if self.source in {"android", "stream"} and self.mock_telemetry:
            raise ValueError("Mock telemetry is allowed only with simulated sources")
        if self.source == "mp4" and not Path(self.mp4).is_file():
            raise ValueError("Select an existing local MP4 file")
        if self.latency_ms:
            delayed_frames = math.ceil(self.latency_ms*self.fps/1000)+2
            if delayed_frames*self.width*self.height*4 > 256*1024*1024:
                raise ValueError("Synthetic latency would buffer over 256 MiB. Reduce latency, FPS or resolution.")
        return self

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Configuration must be a JSON object")
        try:
            return cls(**data).validate()
        except TypeError as exc:
            raise ValueError(f"Invalid configuration: {exc}") from exc

    def save(self, path):
        self.validate()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
