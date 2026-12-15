"""Camera host config, go2rtc source generation and deploy files."""
from pathlib import Path

import pytest

from alterego_camera.config import CameraHostConfig, ConfigError, go2rtc_sources

ROOT = Path(__file__).resolve().parents[1]


def test_example_config_loads():
    cfg = CameraHostConfig.load(ROOT / "deploy" / "camera.toml.example")
    assert cfg.camera.kind == "v4l2" and cfg.server.port == 8780 and not cfg.simulation


@pytest.mark.parametrize("encoder,suffix", [("software", "#video=h264"), ("vaapi", "#hardware=vaapi"),
                                            ("nvenc", "#hardware=cuda"), ("v4l2m2m", "#hardware=v4l2m2m"),
                                            ("passthrough", "#video=copy")])
def test_go2rtc_encoder_options(encoder, suffix):
    cfg = CameraHostConfig()
    cfg.camera.kind, cfg.camera.encoder = "v4l2", encoder
    src = go2rtc_sources(cfg.validate())["station_cam"]
    assert src.startswith("ffmpeg:device?video=${ALTEREGO_V4L2_DEVICE}&") and src.endswith(suffix)


def test_stereo_pair_publishes_two_streams():
    cfg = CameraHostConfig()
    cfg.camera.kind, cfg.camera.layout = "v4l2", "stereo_pair"
    srcs = go2rtc_sources(cfg.validate())
    assert list(srcs) == ["station_cam_left", "station_cam_right"]
    assert "ALTEREGO_V4L2_DEVICE_RIGHT" in srcs["station_cam_right"]


def test_ring_rules(tmp_path):
    cfg = CameraHostConfig()
    cfg.camera.kind, cfg.camera.encoder = "ring", "passthrough"
    assert go2rtc_sources(cfg.validate())["station_cam"].startswith("ring:")
    cfg.camera.layout = "stereo_pair"
    with pytest.raises(ConfigError):
        cfg.validate()
    bad = tmp_path / "bad.toml"
    bad.write_text('[camera]\nkind = "v4l2"\nmoonraker_url = "x"\n')
    with pytest.raises(ConfigError):
        CameraHostConfig.load(bad)


def test_unauthenticated_only_in_sim():
    cfg = CameraHostConfig()
    cfg.server.allow_unauthenticated_sim = True
    with pytest.raises(ConfigError):
        cfg.validate()


def test_camera_host_has_no_motion_or_serial():
    files = list((ROOT / "alterego_camera").rglob("*.py")) + [ROOT / "requirements.txt"]
    text = "\n".join(p.read_text(encoding="utf-8") for p in files).lower()
    for word in ("moonraker", "pyserial", "import serial", "klipper"):
        assert word not in text, word
    unit = (ROOT / "deploy" / "systemd" / "alterego-camera.service").read_text()
    assert "dialout" not in unit and "EnvironmentFile=" in unit and "NoNewPrivileges=yes" in unit
