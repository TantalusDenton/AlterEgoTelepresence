"""CLI: ``serve``, ``sim`` (no camera) and ``go2rtc-config`` (print the stream section)."""
from __future__ import annotations

import argparse
import sys

from . import logs
from .config import CameraHostConfig, ConfigError, go2rtc_sources


def _serve(cfg: CameraHostConfig) -> int:
    import uvicorn
    from .service import create_app
    logs.setup(cfg.server.log_level)
    uvicorn.run(create_app(cfg), host=cfg.server.host, port=cfg.server.port, log_config=None,
                access_log=False)
    return 0


def _print_go2rtc(cfg: CameraHostConfig) -> int:
    print("streams:")
    for name, src in go2rtc_sources(cfg).items():
        print(f"  {name}:")
        print(f'    - "{src}"')
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="alterego_camera")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="run with the camera configuration")
    serve.add_argument("--config", default="/etc/alterego-camera/camera.toml")
    sim = sub.add_parser("sim", help="simulated camera (no hardware, no go2rtc)")
    sim.add_argument("--host", default="127.0.0.1")
    sim.add_argument("--port", type=int, default=8780)
    sim.add_argument("--no-auth", action="store_true", help="accept clients without a token (simulation only)")
    sim.add_argument("--stereo", action="store_true", help="simulate a stereo pair")
    gen = sub.add_parser("go2rtc-config", help="print the go2rtc 'streams:' section for a config")
    gen.add_argument("--config", default="/etc/alterego-camera/camera.toml")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "serve":
            return _serve(CameraHostConfig.load(args.config))
        if args.cmd == "go2rtc-config":
            return _print_go2rtc(CameraHostConfig.load(args.config))
        cfg = CameraHostConfig.simulated()
        cfg.server.host, cfg.server.port = args.host, args.port
        cfg.server.allow_unauthenticated_sim = args.no_auth
        if args.stereo:
            cfg.camera.layout = "stereo_pair"
        return _serve(cfg.validate())
    except (ConfigError, OSError, ValueError) as exc:
        print(f"alterego_camera: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
