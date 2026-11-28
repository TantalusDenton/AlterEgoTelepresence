"""Launch the actual panel, exercise the source selector and capture a QA image."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from CaptureService.config import CaptureConfig
from CaptureService.panel import ControlPanel


def main():
    panel = ControlPanel(CaptureConfig())
    failures = []
    def check():
        try:
            # Editable chooser supports USB serial selection AND wireless endpoint entry.
            panel.device.configure(values=('SIMULATED_USB', '192.0.2.1:5555'))
            panel.variables['serial'].set('192.0.2.1:5555')
            assert panel.device.get() == '192.0.2.1:5555'
            assert panel.preview_count > 0, 'No preview frames were rendered'
            if panel.session:
                assert panel.session.capture.snapshot()['state'] == 'streaming'
            try:
                import cv2
                from CaptureService.sources import WindowsCaptureSource
            except ImportError:
                print('UI screenshot omitted: optional WGC dependencies unavailable')
                return
            source = WindowsCaptureSource(CaptureConfig(width=1120, height=850), panel.root.title())
            try:
                frame = source.read(2)
                assert frame is not None, 'No panel screenshot'
                (ROOT/'Saved').mkdir(exist_ok=True)
                cv2.imwrite(str(ROOT/'Saved/panel-smoke.png'), frame.pixels)
            finally:
                source.close()
        except Exception as exc:
            failures.append(exc)
    panel.root.after(100, panel.start)
    panel.root.after(2200, check)
    panel.root.after(3000, panel.close)
    panel.run()
    assert not failures, failures
    print(f'UI: {panel.preview_count} preview frames; source selector and clean shutdown passed')


if __name__ == '__main__':
    main()
