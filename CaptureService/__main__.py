import argparse
import json
import signal
import sys
import time

from .config import CaptureConfig, ROOT
from .service import SessionManager


def main():
    parser = argparse.ArgumentParser(description="AlterEgoDrone local video capture (no flight controls)")
    parser.add_argument("--config", default=str(ROOT / "Config" / "default.json"))
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--source", choices=["synthetic", "mp4", "android", "stream"])
    parser.add_argument("--url", help="Network stream URL for --source stream (e.g. go2rtc RTSP)")
    parser.add_argument("--mapping", help="Shared-memory mapping name (Station: AlterEgoStation.Video.v1)")
    parser.add_argument("--mp4")
    parser.add_argument("--duration", type=float, help="Headless run duration in seconds")
    parser.add_argument("--smoke-ui", action="store_true", help="Open panel briefly, validate preview then close")
    args = parser.parse_args()
    try:
        config = CaptureConfig.load(args.config)
        if args.source:
            config.source = args.source
        if args.mp4:
            config.mp4 = args.mp4
        if args.url:
            config.url = args.url
        if args.mapping:
            config.mapping = args.mapping
        config.validate()
        if not args.headless:
            from .panel import ControlPanel
            return ControlPanel(config).run(smoke=args.smoke_ui)
        session = SessionManager(config)
        signal.signal(signal.SIGINT, lambda *_: session.capture.stop_event.set())
        signal.signal(signal.SIGTERM, lambda *_: session.capture.stop_event.set())
        session.start()
        deadline = time.monotonic()+args.duration if args.duration else float("inf")
        try:
            while time.monotonic() < deadline and not session.capture.stop_event.wait(1):
                print(json.dumps(session.capture.snapshot(), allow_nan=False), flush=True)
        finally:
            session.stop()
        return 0
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"AlterEgoDrone: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
