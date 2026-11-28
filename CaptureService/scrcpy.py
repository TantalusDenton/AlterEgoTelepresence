from pathlib import Path
import subprocess
from .android import run


class ScrcpyProcessManager:
    TITLE = "AlterEgoDrone View Only"

    def __init__(self, config):
        self.config, self.process, self.log = config, None, None
        self.TITLE = f"{type(self).TITLE} [{config.mapping}]"

    def window_handle(self):
        """Match the owned scrcpy PID, so an orphan/other session cannot be captured."""
        if not self.alive():
            return None
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [callback, wintypes.LPARAM]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        found = []
        @callback
        def visit(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self.process.pid:
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, title, 512)
                if title.value == self.TITLE:
                    found.append(hwnd)
                    return False
            return True
        user32.EnumWindows(visit, 0)
        return found[0] if found else None

    def command(self, serial, help_text):
        c = self.config
        args = [c.scrcpy, "--serial", serial, "--window-title", self.TITLE,
                "--no-control", "--no-audio", "--window-borderless",
                f"--max-size={max(c.width, c.height)}", f"--max-fps={c.fps}",
                f"--video-codec={c.codec}", f"--video-bit-rate={c.bitrate}",
                "--video-buffer=0", f"--window-width={c.width}", f"--window-height={c.height}"]
        for flag in ("--no-control", "--no-audio", "--video-buffer", "--window-borderless", "--video-codec"):
            if flag not in help_text:
                raise RuntimeError(f"Installed scrcpy lacks {flag}; install a current official release.")
        # --hwdec is recent: inspect the installed binary, never assume support.
        if "--hwdec" in help_text:
            args.append("--hwdec=" + {"software": "disabled"}.get(c.decoder, c.decoder))
        elif c.decoder != "auto":
            raise RuntimeError("This scrcpy does not expose --hwdec. Use decoder=auto or update scrcpy.")
        return args

    def start(self, serial):
        self.stop()
        result = run([self.config.scrcpy, "--help"])
        if result.returncode:
            raise RuntimeError("scrcpy --help failed")
        args = self.command(serial, result.stdout + result.stderr)
        path = Path(__file__).resolve().parents[1] / "Saved" / "scrcpy.log"
        path.parent.mkdir(exist_ok=True)
        self.log = path.open("ab", buffering=0)
        try:
            self.process = subprocess.Popen(args, stdout=self.log, stderr=self.log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except BaseException:
            self.stop()
            raise

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def stop(self):
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            self.process = None
        if self.log:
            self.log.close()
            self.log = None
