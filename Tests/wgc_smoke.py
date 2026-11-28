"""Real Windows Graphics Capture test against a local animated test window."""
from pathlib import Path
import sys
import time
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from CaptureService.config import CaptureConfig
from CaptureService.sources import WindowsCaptureSource


def main():
    root = tk.Tk()
    root.title('AED WGC TEST WINDOW - SIMULATION')
    root.geometry('640x360')
    canvas = tk.Canvas(root, background='#163758', highlightthickness=0)
    canvas.pack(fill='both', expand=True)
    text = canvas.create_text(320, 140, text='SIMULATED VIDEO\nNative Windows capture test', fill='white', font=('Segoe UI', 24), justify='center')
    bar = canvas.create_rectangle(10, 220, 70, 300, fill='#45ebc0', outline='')
    root.update()
    source = WindowsCaptureSource(CaptureConfig(), root.title())
    deadline, frames, seen, frozen = time.monotonic()+3, 0, set(), None
    try:
        while time.monotonic() < deadline:
            x = int(time.monotonic()*160) % 560
            canvas.coords(bar, x, 220, x+60, 300)
            root.update()
            frame = source.read(.02)
            if frame:
                frames += 1
                assert frame.width == 1280 and frame.height == 720
                assert memoryview(frame.pixels).nbytes == 1280*720*4
                seen.add(hash(frame.pixels.tobytes()))
                frozen = frame
            time.sleep(.01)
        assert frames >= 5 and len(seen) >= 5, f'WGC did not deliver changing video ({frames} frames)'
        (ROOT/'Saved').mkdir(exist_ok=True)
        import cv2
        cv2.imwrite(str(ROOT/'Saved/wgc-smoke.png'), frozen.pixels)
        # Stop animating: identical repeated callbacks must not refresh stale data.
        freeze_deadline = time.monotonic()+.5
        while time.monotonic() < freeze_deadline:
            root.update()
            source.read(.02)
        assert source.read(.3) is None, 'Frozen pixels were republished as fresh video'
        print(f'WGC: {frames} frames, {len(seen)} changing images; freeze detection passed')
    finally:
        source.close()
        root.destroy()


if __name__ == '__main__':
    main()
