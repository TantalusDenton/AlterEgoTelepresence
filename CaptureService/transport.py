"""Latest-frame BGRA transport; see Shared/PROTOCOL.md and VideoProtocol.h."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import mmap
import os
import struct
import threading
import time

MAGIC = 0x31444541  # AED1, little endian
VERSION = 1
HEADER = struct.Struct("<8I4Q3dfI32x")
HEADER_SIZE = 128
assert HEADER.size == HEADER_SIZE
SIMULATED, CONNECTED, MOCK_TELEMETRY = 1, 2, 4


def qpc():
    if os.name == "nt":
        value = ctypes.c_longlong()
        ctypes.windll.kernel32.QueryPerformanceCounter(ctypes.byref(value))
        return value.value
    return time.perf_counter_ns()


def qpc_frequency():
    if os.name == "nt":
        value = ctypes.c_longlong()
        ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(value))
        return value.value
    return 1000000000


class VideoFrameTransport:
    def __init__(self, name, width, height, writer=False):
        self.name, self.capacity = name, width * height * 4
        self.writer, self.sequence, self.mutex, self.owner = writer, 0, None, None
        self.buffer = None
        self.local_lock = threading.Lock()
        if os.name != "nt":
            raise RuntimeError("Named frame transport requires Windows")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateMutexW.restype = wintypes.HANDLE
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.WaitForSingleObject.restype = wintypes.DWORD
        self.kernel.ReleaseMutex.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        try:
            if writer:
                self.owner = self.kernel.CreateMutexW(None, False, "Local\\" + name + ".Writer")
                if not self.owner:
                    raise ctypes.WinError(ctypes.get_last_error())
                if ctypes.get_last_error() == 183:
                    raise RuntimeError("A capture service already owns this mapping. Stop it first.")
            self.mutex = self.kernel.CreateMutexW(None, False, "Local\\" + name + ".Mutex")
            if not self.mutex:
                raise ctypes.WinError(ctypes.get_last_error())
            self.buffer = mmap.mmap(-1, HEADER_SIZE + self.capacity, tagname="Local\\" + name,
                                    access=mmap.ACCESS_WRITE)
            if writer:
                with self.lock(1000) as acquired:
                    if not acquired:
                        raise RuntimeError("Frame transport lock timed out")
                    self.buffer[:] = b"\0" * (HEADER_SIZE + self.capacity)
        except BaseException:
            self.close()
            raise

    @contextmanager
    def lock(self, timeout=0):
        with self.local_lock:
            result = self.kernel.WaitForSingleObject(self.mutex, timeout)
            acquired = result in (0, 0x80)  # WAIT_OBJECT_0 or WAIT_ABANDONED
            try:
                yield acquired
            finally:
                if acquired:
                    self.kernel.ReleaseMutex(self.mutex)

    def publish(self, pixels, width, height, captured, flags=CONNECTED, fps=0.0,
                telemetry=None, started=0):
        if not self.writer:
            raise RuntimeError("Read-only transport")
        data = memoryview(pixels).cast("B")
        size = width * height * 4
        if len(data) != size or size > self.capacity:
            raise ValueError("Frame dimensions/payload exceed configured transport capacity")
        with self.lock() as acquired:
            if not acquired:
                return False
            self.sequence += 1
            telemetry = telemetry or {}
            battery = telemetry.get("battery_pct")
            latitude, longitude = telemetry.get("latitude"), telemetry.get("longitude")
            recording = telemetry.get("recording")
            if not flags & MOCK_TELEMETRY:
                battery = latitude = longitude = recording = None
            values = (MAGIC, VERSION, HEADER_SIZE, width, height, width * 4, size, flags,
                      self.sequence, captured, qpc_frequency(), started,
                      battery if battery is not None else float("nan"),
                      latitude if latitude is not None else float("nan"),
                      longitude if longitude is not None else float("nan"), fps,
                      0 if recording is None else (2 if recording else 1))
            self.buffer[HEADER_SIZE:HEADER_SIZE + size] = data
            HEADER.pack_into(self.buffer, 0, *values)
            return True

    def snapshot(self, last_sequence=None):
        with self.lock() as acquired:
            if not acquired:
                return None
            h = HEADER.unpack_from(self.buffer)
            magic, version, header_size, width, height, stride, size, flags = h[:8]
            if magic != MAGIC:
                return None
            if version != VERSION or header_size != HEADER_SIZE:
                raise ValueError("Incompatible frame protocol")
            if width < 1 or height < 1 or stride != width * 4 or size != stride * height or size > self.capacity or h[10] <= 0:
                raise ValueError("Malformed frame header")
            if h[8] == last_sequence:
                return None
            return h, self.buffer[HEADER_SIZE:HEADER_SIZE + size]

    def invalidate(self):
        if self.writer and self.buffer:
            with self.lock(100) as acquired:
                if acquired:
                    # Keep timestamp and frame: consumers show stale immediately via flag.
                    flags = struct.unpack_from("<I", self.buffer, 28)[0]
                    struct.pack_into("<I", self.buffer, 28, flags & ~CONNECTED)

    def close(self):
        if self.buffer is not None:
            self.buffer.close()
            self.buffer = None
        for name in ("mutex", "owner"):
            handle = getattr(self, name, None)
            if handle:
                self.kernel.CloseHandle(handle)
                setattr(self, name, None)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
