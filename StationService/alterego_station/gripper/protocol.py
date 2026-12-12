"""AlterEgo gripper serial protocol v1 (see Firmware/AlterEgoGripper/PROTOCOL.md).

Line framing, ASCII, max 63 characters before the newline:

  host -> device   @<seq> <CMD> [arg]*<crc>\\n
  device -> host   !<seq> OK <CMD> [key=value ...]*<crc>\\n
                   !<seq> ERR <CMD> <code>*<crc>\\n
                   #STATUS key=value ...*<crc>\\n     (unsolicited, ~10 Hz)

``seq`` is 1..65535. ``crc`` is two upper-case hex digits of CRC-8 (poly 0x07,
init 0x00) over every byte before ``*``. Lines with a bad CRC are ignored.
"""
from __future__ import annotations

from dataclasses import dataclass, field

PROTOCOL = 1
MAX_LINE = 63
COMMANDS = {"HELLO", "GET_STATUS", "SET_GRIP", "READ_FORCE", "RELEASE", "STOP",
            "CALIBRATE_ZERO", "CALIBRATE_SCALE", "SET_FORCE_LIMIT", "CLEAR_FAULT"}


def crc8(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode(seq: int, command: str, *args: int | str) -> bytes:
    if command not in COMMANDS:
        raise ValueError(f"unknown command {command}")
    if not 1 <= seq <= 65535:
        raise ValueError("seq out of range")
    body = " ".join([f"@{seq}", command, *(str(a) for a in args)])
    line = f"{body}*{crc8(body.encode()):02X}"
    if len(line) > MAX_LINE:
        raise ValueError("frame too long")
    return (line + "\n").encode()


@dataclass
class Frame:
    kind: str                      # reply | status
    seq: int = 0
    ok: bool = True
    command: str = ""
    error: str = ""
    fields: dict[str, str] = field(default_factory=dict)


def decode(raw: bytes | str) -> Frame | None:
    """Parse one line. Returns None for noise, bad CRC or malformed frames."""
    line = raw.decode("ascii", "replace") if isinstance(raw, bytes) else raw
    line = line.strip()
    if len(line) > 160 or "*" not in line:
        return None
    body, _, crc_text = line.rpartition("*")
    try:
        if int(crc_text, 16) != crc8(body.encode()) or len(crc_text) != 2:
            return None
    except ValueError:
        return None
    parts = body.split()
    if not parts:
        return None
    kv = {}
    for token in parts:
        if "=" in token:
            k, _, v = token.partition("=")
            kv[k] = v
    if parts[0] == "#STATUS":
        return Frame(kind="status", fields=kv)
    if parts[0].startswith("!") and len(parts) >= 3:
        try:
            seq = int(parts[0][1:])
        except ValueError:
            return None
        if parts[1] == "OK":
            return Frame(kind="reply", seq=seq, ok=True, command=parts[2], fields=kv)
        if parts[1] == "ERR":
            return Frame(kind="reply", seq=seq, ok=False, command=parts[2],
                         error=parts[3] if len(parts) > 3 else "UNKNOWN", fields=kv)
    return None
