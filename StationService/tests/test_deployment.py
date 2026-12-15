"""Static checks of the motion-only Klipper config, systemd units and logging."""
import configparser
import json
import logging
from pathlib import Path

from alterego_station.config import Calibration, ConfigError, StationConfig
from alterego_station.logs import JsonFormatter, scrub

ROOT = Path(__file__).resolve().parents[1]


def klipper_sections():
    text = (ROOT / "klipper" / "printer.cfg").read_text()
    parser = configparser.RawConfigParser(strict=True, inline_comment_prefixes=("#",))
    parser.read_string(text)
    return parser


def test_klipper_config_is_motion_only():
    cfg = klipper_sections()
    names = [s.lower() for s in cfg.sections()]
    for forbidden in ("extruder", "heater_bed", "heater_fan", "fan", "verify_heater", "virtual_sdcard",
                      "force_move", "heater_generic", "temperature_sensor"):
        assert not any(n == forbidden or n.startswith(forbidden + " ") for n in names), forbidden
    for required in ("mcu", "printer", "stepper_x", "stepper_y", "stepper_z", "safe_z_home", "idle_timeout"):
        assert required in names
    # Heater MOSFET gates are actively held low, extruder driver kept disabled.
    pins = cfg.get("static_digital_output alterego_safe_outputs", "pins").replace(" ", "").split(",")
    assert "!PC8" in pins and "!PC9" in pins and "PD1" in pins
    assert "/dev/serial/by-id/" in cfg.get("mcu", "serial")


def test_klipper_pins_match_skr_mini_e3_v3_sample():
    cfg = klipper_sections()
    expected = {
        "stepper_x": ("PB13", "!PB12", "!PB14", "^PC0"),
        "stepper_y": ("PB10", "!PB2", "!PB11", "^PC1"),
        "stepper_z": ("PB0", "PC5", "!PB1", "^PC2"),
    }
    for sec, (step, d, en, endstop) in expected.items():
        assert cfg.get(sec, "step_pin") == step
        assert cfg.get(sec, "dir_pin") == d
        assert cfg.get(sec, "enable_pin") == en
        assert cfg.get(sec, "endstop_pin") == endstop
    assert cfg.get("stepper_z", "rotation_distance") == "8"
    addresses = {cfg.get(f"tmc2209 {s}", "uart_address") for s in ("stepper_x", "stepper_y", "stepper_z")}
    assert addresses == {"0", "2", "1"}
    assert float(cfg.get("safe_z_home", "z_hop")) > 0


def test_systemd_units_never_auto_home_and_restart_safely():
    unit = (ROOT / "deploy" / "systemd" / "alterego-station.service").read_text()
    assert "Restart=on-failure" in unit and "ExecStart=" in unit
    assert "G28" not in unit and "home" not in unit.split("ExecStart=")[1].split("\n")[0]
    assert "NoNewPrivileges=yes" in unit
    assert "EnvironmentFile=" in unit


def test_example_config_loads_and_hardware_requires_by_id_port(tmp_path):
    cfg = StationConfig.load(ROOT / "deploy" / "station.toml.example")
    assert cfg.motion.kind == "moonraker" and cfg.gripper.port.startswith("/dev/serial/by-id/")
    assert cfg.camera_host.url.startswith("http://") and "8780" in cfg.camera_host.url
    bad = tmp_path / "bad.toml"
    bad.write_text('[gripper]\nkind = "arduino"\nport = ""\n')
    try:
        StationConfig.load(bad)
        raise AssertionError("expected ConfigError")
    except ConfigError:
        pass


def test_calibration_roundtrip(tmp_path):
    path = tmp_path / "cal.json"
    assert Calibration.load(path).validated is False      # missing file = commissioning mode
    cal = Calibration(validated=True, validated_by="artem")
    cal.save(path)
    assert Calibration.load(path).validated_by == "artem"


def test_logging_scrubs_credentials():
    assert "abc123" not in scrub("Authorization: Bearer abc123")
    assert "zzz" not in scrub("refresh_token=zzz&device_id=1")
    rec = logging.makeLogRecord({"msg": "token=hunter2", "levelname": "INFO", "name": "x"})
    out = json.loads(JsonFormatter().format(rec))
    assert "hunter2" not in out["msg"]


def test_legacy_camera_section_is_rejected_with_a_pointer(tmp_path):
    old = tmp_path / "old.toml"
    old.write_text('[camera]\nkind = "ring"\n')
    try:
        StationConfig.load(old)
        raise AssertionError("expected ConfigError")
    except ConfigError as exc:
        assert "camera_host" in str(exc)


# ---- Raspberry Pi 2 control host -------------------------------------------------
# Packages verified to install from piwheels/PyPI as cp311 linux_armv7l or pure-Python wheels.
PI_OK = {"starlette", "uvicorn", "websockets", "httpx", "pyserial"}


def _requirements():
    names = []
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            names.append(line)
    return names


def test_pi2_requirements_are_light_and_pinned():
    reqs = _requirements()
    assert reqs, "requirements.txt is empty"
    for req in reqs:
        assert "==" in req, f"{req} is not pinned"
        name = req.split("==")[0].lower()
        assert "[" not in name, f"{req}: extras pull compiled packages (uvloop, httptools, watchfiles)"
        assert name in PI_OK, f"{name} not verified on armv7"
    pyproject = (ROOT / "pyproject.toml").read_text().lower()
    for heavy in ("fastapi", "pydantic", "uvicorn[standard]", "opencv", "numpy", "av"):
        assert f'"{heavy}' not in pyproject, heavy


def test_control_host_has_no_video_code():
    text = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "alterego_station").rglob("*.py")).lower()
    for word in ("go2rtc", "rtsp://", "v4l2", "import cv2", "ffmpeg", "from fastapi", "import fastapi"):
        assert word not in text, word
    assert not (ROOT / "alterego_station" / "camera").exists()


def test_pi2_installer_and_unit():
    inst = (ROOT / "deploy" / "install-pi2.sh").read_text()
    assert "--only-binary=:all:" in inst and "piwheels" in inst
    assert "go2rtc" not in inst and "video" not in inst.split("usermod")[1].split("\n")[0]
    unit = (ROOT / "deploy" / "systemd" / "alterego-station.service").read_text()
    assert "go2rtc" not in unit and "SupplementaryGroups=dialout\n" in unit and "MemoryMax=" in unit
    env = (ROOT / "deploy" / "station.env.example").read_text()
    assert "RING_" not in env and "ALTEREGO_CAMERA_TOKEN=" in env
