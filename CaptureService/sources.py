from dataclasses import dataclass
from pathlib import Path
import subprocess
import threading
import time
import zlib

from .transport import qpc


@dataclass
class VideoFrame:
    pixels: object
    width: int
    height: int
    captured: int


class LatestFrame:
    """One slot. Overwrite/drop instead of building a producer queue."""
    def __init__(self):
        self.condition = threading.Condition()
        self.frame = None
        self.error = None
        self.closed = False

    def put(self, frame):
        with self.condition:
            self.frame = frame
            self.condition.notify_all()

    def read(self, timeout=.1):
        with self.condition:
            if self.frame is None and not self.closed and self.error is None:
                self.condition.wait(timeout)
            if self.error:
                raise RuntimeError(str(self.error))
            if self.closed and self.frame is None:
                raise RuntimeError("Video source closed")
            frame, self.frame = self.frame, None
            return frame

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()


class SyntheticSource:
    def __init__(self, config):
        self.config, self.index = config, 0
        self.closed = False
        w, h = config.width, config.height
        self.background = bytearray(w * h * 4)
        for y in range(h):
            color = bytes((110 + y * 80 // h, 60 + y * 90 // h, 35, 255))
            self.background[y*w*4:(y+1)*w*4] = color * w

    def read(self, timeout=.1):
        if self.closed:
            raise RuntimeError("Synthetic source closed")
        w, h = self.config.width, self.config.height
        frame = self.background.copy()
        x = (self.index * 9) % w
        self.index += 1
        for y in range(h):
            start = (y*w + x)*4
            frame[start:start+4] = b"\x30\xff\xff\xff"
        # Moving horizon and bars make frozen frames immediately apparent.
        y = (h // 2 + self.index) % h
        frame[y*w*4:(y+2)*w*4] = b"\xff\xff\xff\xff" * min(w * 2, (h-y)*w)
        return VideoFrame(frame, w, h, qpc())

    def close(self):
        self.closed = True


class FFmpegSource(LatestFrame):
    """Decodes an FFmpeg input to BGRA on a reader thread; the consumer takes the latest frame only."""
    failure = "FFmpeg stopped. See Saved/ffmpeg.log."

    def __init__(self, config, input_args):
        super().__init__()
        self.config = config
        args = [config.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", *input_args,
                "-an", "-sn", "-vf",
                f"fps={config.fps},scale={config.width}:{config.height}:force_original_aspect_ratio=decrease,"
                f"pad={config.width}:{config.height}:(ow-iw)/2:(oh-ih)/2:black",
                "-threads", "2", "-pix_fmt", "bgra", "-f", "rawvideo", "pipe:1"]
        log_path = Path(__file__).resolve().parents[1] / "Saved" / "ffmpeg.log"
        log_path.parent.mkdir(exist_ok=True)
        self.log = log_path.open("ab", buffering=0)
        try:
            self.process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=self.log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except BaseException:
            self.log.close()
            raise
        self.thread = threading.Thread(target=self._decode, name="MP4Decode", daemon=True)
        self.thread.start()

    def _decode(self):
        try:
            size = self.config.width * self.config.height * 4
            while not self.closed:
                pixels = bytearray(size)
                view, offset = memoryview(pixels), 0
                while offset < size and not self.closed:
                    count = self.process.stdout.readinto(view[offset:])
                    if not count:
                        if not self.closed:
                            raise RuntimeError(self.failure)
                        return
                    offset += count
                if offset == size:
                    self.put(VideoFrame(pixels, self.config.width, self.config.height, qpc()))
        except Exception as exc:
            self.error = exc

    def close(self):
        super().close()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(3)
        self.thread.join(3)
        self.process.stdout.close()
        self.log.close()


class MP4Source(FFmpegSource):
    failure = "FFmpeg stopped. See Saved/ffmpeg.log; check the selected MP4."

    def __init__(self, config):
        if not Path(config.mp4).is_file():
            raise ValueError("MP4 file does not exist")
        # Input read is paced (-re) and looped.
        super().__init__(config, ["-stream_loop", "-1", "-re", "-i", str(Path(config.mp4).resolve())])


class StreamSource(FFmpegSource):
    """Live network stream, e.g. the go2rtc RTSP restream of the Station camera.

    Low-latency flags: no input buffering, frames dropped rather than queued. When the
    upstream session ends (Ring live view ends after a few minutes) FFmpeg exits and the
    service marks the feed unavailable and reconnects; nothing is replayed.
    """
    failure = "Network stream ended or is unreachable. See Saved/ffmpeg.log."

    def __init__(self, config):
        args = ["-fflags", "nobuffer", "-flags", "low_delay", "-analyzeduration", "500000",
                "-probesize", "500000"]
        if config.url.lower().startswith(("rtsp://", "rtsps://")):
            args += ["-rtsp_transport", "tcp", "-timeout", "5000000"]
        super().__init__(config, args + ["-i", config.url])


class WindowsCaptureSource(LatestFrame):
    def __init__(self, config, title, window_hwnd=None):
        super().__init__()
        try:
            from windows_capture import WindowsCapture
            import cv2
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("Install capture dependencies: Scripts/setup.ps1 -InstallCaptureDeps") from exc
        self.config, self.last_time, self.last_checksum = config, 0.0, None
        # Stable public wrapper API, pinned in requirements.txt. Borderless scrcpy
        # avoids adding a Windows title bar to the video texture.
        self.capture = WindowsCapture(cursor_capture=False, draw_border=False,
            monitor_index=None, window_name=title if window_hwnd is None else None,
            window_hwnd=window_hwnd, minimum_update_interval=max(1, round(1000/config.fps)))

        @self.capture.event
        def on_frame_arrived(frame, capture_control):
            try:
                now = time.monotonic()
                if self.closed:
                    capture_control.stop()
                    return
                # Allow scheduler jitter around a 30 Hz source; a strict 33.333 ms
                # cutoff can otherwise discard every second 30 Hz callback.
                if now - self.last_time < .9 / config.fps:
                    return
                self.last_time = now
                captured = qpc()  # CPU arrival; NOT Android camera time.
                image = frame.frame_buffer
                ih, iw = image.shape[:2]
                scale = min(config.width / iw, config.height / ih)
                w, h = max(1, round(iw*scale)), max(1, round(ih*scale))
                output = np.zeros((config.height, config.width, 4), dtype=np.uint8)
                output[:, :, 3] = 255
                x, y = (config.width-w)//2, (config.height-h)//2
                output[y:y+h, x:x+w] = cv2.resize(image, (w, h), interpolation=cv2.INTER_AREA)
                checksum = zlib.crc32(memoryview(output))
                if checksum == self.last_checksum:
                    return  # Conservative frozen-image detection, even if WGC repeats callbacks.
                self.last_checksum = checksum
                self.put(VideoFrame(output, config.width, config.height, captured))
            except Exception as exc:
                self.error = exc
                capture_control.stop()

        @self.capture.event
        def on_closed():
            self.close_event_only()

        self.control = self.capture.start_free_threaded()

    def close_event_only(self):
        super().close()

    def close(self):
        super().close()
        if getattr(self, "control", None):
            self.control.stop()
            self.control.wait()
            self.control = None
