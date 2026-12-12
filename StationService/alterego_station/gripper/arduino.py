"""Arduino gripper/load-cell adapter over USB serial (protocol v1).

Opens a stable ``/dev/serial/by-id/...`` path, reconnects after unplug, keeps the
firmware's host watchdog fed with GET_STATUS, and reports disconnects as health
faults. Never blocks the control loop: all I/O runs in a reader thread.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time

from .base import GripperBackend, GripperState
from .protocol import PROTOCOL, Frame, decode, encode

log = logging.getLogger(__name__)


def _open_serial(port: str, baud: int):
    import serial  # pyserial
    return serial.serial_for_url(port, baudrate=baud, timeout=0.05, write_timeout=0.2)


class ArduinoGripper(GripperBackend):
    def __init__(self, port: str, baud: int = 115200, ack_timeout_s: float = 0.5,
                 max_force_n: float = 4.0, serial_factory=_open_serial, clock=time.monotonic):
        self.port, self.baud, self.ack_timeout = port, baud, ack_timeout_s
        self.max_force_n = max_force_n
        self.serial_factory, self.clock = serial_factory, clock
        self.state = GripperState(message="not connected", attached=False)
        self._ser = None
        self._seq = 0
        self._pending: dict[int, tuple[threading.Event, list]] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_status = 0.0
        self._last_poll = 0.0

    # ---- lifecycle -------------------------------------------------------
    async def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="ArduinoGripper", daemon=True)
        self._thread.start()

    async def close(self) -> None:
        self._stop.set()
        if self._thread:
            await asyncio.to_thread(self._thread.join, 2)
        self._disconnect("closed")

    def _disconnect(self, reason: str):
        ser, self._ser = self._ser, None
        if ser:
            try:
                ser.close()
            except Exception:
                pass
        if self.state.connected:
            log.warning("gripper disconnected: %s", reason)
        self.state.connected = False
        self.state.force_healthy = False
        self.state.message = reason
        with self._lock:
            for event, box in self._pending.values():
                box.append(None)
                event.set()
            self._pending.clear()

    def _run(self):
        buf = b""
        while not self._stop.is_set():
            if self._ser is None:
                try:
                    self._ser = self.serial_factory(self.port, self.baud)
                    buf = b""
                    # Opening the port resets most Arduinos; allow the bootloader to finish.
                    self._stop.wait(2.0)
                    threading.Thread(target=self._handshake, daemon=True).start()
                except Exception as exc:
                    self.state.message = f"serial unavailable: {exc}"
                    self._stop.wait(2.0)
                    continue
            try:
                chunk = self._ser.read(128)
            except Exception as exc:
                self._disconnect(f"serial error: {exc}")
                continue
            if chunk:
                buf += chunk
                if len(buf) > 512:
                    buf = buf[-256:]
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    frame = decode(line)
                    if frame:
                        self._handle(frame)

    def _handshake(self):
        try:
            reply = self._request("HELLO")
            if not reply or not reply.ok:
                raise RuntimeError("no HELLO reply")
            proto = int(reply.fields.get("proto", "0"))
            if proto != PROTOCOL:
                raise RuntimeError(f"firmware protocol {proto}, expected {PROTOCOL}")
            self.state.firmware = reply.fields.get("fw", "?")
            self.state.connected = True
            self.state.message = "connected"
            self._request("SET_FORCE_LIMIT", int(self.max_force_n * 1000))
            log.info("gripper firmware %s on %s", self.state.firmware, self.port)
        except Exception as exc:
            self._disconnect(f"handshake failed: {exc}")

    def _handle(self, frame: Frame):
        if frame.kind == "status":
            self._apply_status(frame.fields)
            return
        with self._lock:
            pending = self._pending.pop(frame.seq, None)
        if pending:
            event, box = pending
            box.append(frame)
            event.set()
        if frame.fields:
            self._apply_status(frame.fields)

    def _apply_status(self, f: dict[str, str]):
        s = self.state
        try:
            if "att" in f:
                s.attached = f["att"] == "1"
            if "pos" in f and int(f["pos"]) >= 0:
                s.position = int(f["pos"]) / 1000.0
            if "tgt" in f:
                s.target = int(f["tgt"]) / 1000.0
            if "mv" in f:
                s.moving = f["mv"] == "1"
            if "fmn" in f:
                s.force_n = int(f["fmn"]) / 1000.0
            if "raw" in f:
                s.force_raw = int(f["raw"])
            if "sat" in f:
                s.force_saturated = f["sat"] == "1"
            if "hx" in f:
                s.force_healthy = f["hx"] == "1"
            if "cal" in f:
                s.force_calibrated = f["cal"] == "1"
            if "flt" in f:
                s.fault = "" if f["flt"] == "NONE" else f["flt"]
            self._last_status = self.clock()
        except ValueError:
            log.debug("malformed status %s", f)

    # ---- requests ----------------------------------------------------------
    def _request(self, command: str, *args) -> Frame | None:
        ser = self._ser
        if ser is None:
            raise RuntimeError("gripper disconnected")
        with self._lock:
            self._seq = self._seq % 65535 + 1
            seq = self._seq
            event, box = threading.Event(), []
            self._pending[seq] = (event, box)
        try:
            ser.write(encode(seq, command, *args))
        except Exception as exc:
            self._disconnect(f"write failed: {exc}")
            raise RuntimeError("gripper disconnected") from exc
        if not event.wait(self.ack_timeout):
            with self._lock:
                self._pending.pop(seq, None)
            raise TimeoutError(f"no ACK for {command} (seq {seq})")
        frame = box[0] if box else None
        if frame is None:
            raise RuntimeError("gripper disconnected")
        if not frame.ok:
            raise RuntimeError(f"{command} rejected: {frame.error}")
        return frame

    async def _call(self, command: str, *args) -> Frame | None:
        return await asyncio.to_thread(self._request, command, *args)

    async def refresh(self) -> GripperState:
        now = self.clock()
        self.state.age_s = now - self._last_status if self._last_status else 1e9
        # Feed the firmware's host watchdog and detect a silent device.
        if self.state.connected and now - self._last_poll > 0.25:
            self._last_poll = now
            try:
                await self._call("GET_STATUS")
            except (TimeoutError, RuntimeError) as exc:
                self.state.message = str(exc)
        if self.state.connected and self.state.age_s > 2.0:
            self._disconnect("no status from Arduino for 2 s")
        return self.state

    async def set_grip(self, closed: float) -> None:
        await self._call("SET_GRIP", int(round(min(1.0, max(0.0, closed)) * 1000)))

    async def stop(self) -> None:
        if self.state.connected:
            await self._call("STOP")

    async def release(self) -> None:
        await self._call("RELEASE")

    async def calibrate_zero(self) -> None:
        await self._call("CALIBRATE_ZERO")

    async def clear_fault(self) -> None:
        await self._call("CLEAR_FAULT")
