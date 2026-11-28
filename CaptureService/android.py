from dataclasses import dataclass
import re
import subprocess


def run(args, timeout=10, **kwargs):
    """No shell; device identifiers and endpoints are individual arguments."""
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **kwargs)


@dataclass(frozen=True)
class AndroidDevice:
    serial: str
    state: str
    model: str = "Unknown"


class AndroidConnectionManager:
    def __init__(self, executable="adb", runner=run):
        self.executable, self.runner = executable, runner

    @staticmethod
    def parse_devices(output):
        devices = []
        for line in output.splitlines():
            parts = line.split()
            if len(parts) < 2 or parts[1] not in {"device", "offline", "unauthorized", "recovery", "no"}:
                continue
            model = next((p[6:] for p in parts[2:] if p.startswith("model:")), "Unknown")
            devices.append(AndroidDevice(parts[0], parts[1], model))
        return devices

    def _run(self, *args):
        result = self.runner([self.executable, *args])
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "ADB failed")
        return result.stdout

    def discover(self):
        return self.parse_devices(self._run("devices", "-l"))

    @staticmethod
    def endpoint(value):
        # Explicit host:port; do not accept arbitrary ADB switches.
        if not re.fullmatch(r"[A-Za-z0-9_.-]+:[0-9]{1,5}", value):
            raise ValueError("Enter host:port from Android Wireless debugging")
        if not 1 <= int(value.rsplit(":", 1)[1]) <= 65535:
            raise ValueError("Invalid port")
        return value

    def connect(self, endpoint):
        output = self._run("connect", self.endpoint(endpoint))
        if "connected to" not in output.lower():
            raise RuntimeError(output.strip())
        return output.strip()

    def pair(self, endpoint, code):
        if not re.fullmatch(r"[0-9]{6}", code):
            raise ValueError("Pairing code must contain six digits")
        # Codes never go into diagnostics/log files.
        output = self._run("pair", self.endpoint(endpoint), code)
        if "successfully paired" not in output.lower():
            raise RuntimeError("Pairing failed; reopen the phone's pairing dialog and try again")
        return "Paired. Connect using the separate debugging endpoint."

    def select(self, serial=""):
        devices = self.discover()
        if serial:
            match = next((d for d in devices if d.serial == serial), None)
            if not match:
                raise RuntimeError(f"Device {serial} disconnected. Check USB or wireless debugging.")
            if match.state != "device":
                raise RuntimeError(f"Device is {match.state}. Unlock the phone and authorize USB debugging.")
            return match
        ready = [d for d in devices if d.state == "device"]
        if len(ready) != 1:
            raise RuntimeError("Select one authorized device; unlock/authorize the phone if none are ready.")
        return ready[0]

    def fly_running(self, serial, package="dji.go.v5"):
        result = self.runner([self.executable, "-s", serial, "shell", "pidof", package])
        if result.returncode and result.stderr.strip():
            raise RuntimeError(result.stderr.strip())
        return result.returncode == 0 and bool(result.stdout.strip())


class MockAndroidConnectionManager:
    """Explicit simulator; never mixed into Android discovery."""
    connected = True

    def discover(self):
        return [AndroidDevice("SIMULATED", "device", "Mock Android")] if self.connected else []

    def select(self, serial=""):
        if not self.connected:
            raise RuntimeError("Simulated device disconnected")
        return self.discover()[0]
