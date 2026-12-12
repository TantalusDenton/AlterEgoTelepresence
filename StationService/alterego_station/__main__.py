"""CLI: ``serve``, ``sim`` (no hardware) and the local-only ``calibrate`` command."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import getpass
import json
from pathlib import Path
import sys

from .config import AxisLimits, Calibration, ConfigError, StationConfig
from . import logs


def _serve(cfg: StationConfig) -> int:
    import uvicorn
    from .server import create_app
    logs.setup(cfg.server.log_level)
    app = create_app(cfg)
    uvicorn.run(app, host=cfg.server.host, port=cfg.server.port, log_config=None,
                access_log=False, ws_ping_interval=5, ws_ping_timeout=5)
    return 0


def _calibrate(args) -> int:
    path = Path(args.calibration)
    cal = Calibration.load(path)
    print("Current calibration:\n" + json.dumps(cal.__dict__, default=lambda o: o.__dict__, indent=2))
    if args.show:
        return 0
    for axis in "xyz":
        value = getattr(args, axis)
        if value:
            lo, hi = (float(v) for v in value.split(":"))
            setattr(cal, axis, AxisLimits(lo, hi))
    if args.tip_offset:
        cal.tip_offset = tuple(float(v) for v in args.tip_offset.split(","))
    if args.min_tip_z is not None:
        cal.min_tip_z = args.min_tip_z
    if args.validate:
        print("\nConfirm you performed Docs/STATION_COMMISSIONING.md section 'Travel limits' at the")
        print("printer, with the gripper installed, and observed every limit without collision.")
        if input("Type VALIDATED to continue: ").strip() != "VALIDATED":
            print("Not validated.")
            return 1
        cal.validated = True
        cal.validated_by = args.by or getpass.getuser()
        cal.validated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    elif args.x or args.y or args.z or args.tip_offset:
        cal.validated, cal.validated_by, cal.validated_at = False, "", ""
    cal.save(path)
    print(f"Saved {path} (validated={cal.validated}). Restart alterego-station to apply.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="alterego_station")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="run with the hardware configuration")
    serve.add_argument("--config", default="/etc/alterego-station/station.toml")
    sim = sub.add_parser("sim", help="run fully simulated (no hardware)")
    sim.add_argument("--host", default="127.0.0.1")
    sim.add_argument("--port", type=int, default=8765)
    sim.add_argument("--no-auth", action="store_true", help="accept clients without a token (simulation only)")
    cal = sub.add_parser("calibrate", help="local-only travel limits and gripper-tip offset")
    cal.add_argument("--calibration", default="/var/lib/alterego-station/calibration.json")
    cal.add_argument("--show", action="store_true")
    cal.add_argument("--x", help="min:max machine mm")
    cal.add_argument("--y", help="min:max machine mm")
    cal.add_argument("--z", help="min:max machine mm")
    cal.add_argument("--tip-offset", help="dx,dy,dz of gripper tip from the Klipper toolhead point (mm)")
    cal.add_argument("--min-tip-z", type=float)
    cal.add_argument("--validate", action="store_true")
    cal.add_argument("--by")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "serve":
            return _serve(StationConfig.load(args.config))
        if args.cmd == "sim":
            cfg = StationConfig.simulated()
            cfg.server.host, cfg.server.port = args.host, args.port
            cfg.server.allow_unauthenticated_sim = args.no_auth
            return _serve(cfg.validate())
        return _calibrate(args)
    except (ConfigError, OSError) as exc:
        print(f"alterego_station: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
