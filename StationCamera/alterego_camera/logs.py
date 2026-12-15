"""Structured JSON logging to stdout (captured by journald). Secrets are scrubbed."""
from __future__ import annotations

import json
import logging
import re
import time

_SECRET = re.compile(r"(?i)(token|api[_-]?key|password|refresh_token|authorization)([\"'=: ]+)(bearer\s+)?([^\s\"'&,]+)")
_STD = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


def scrub(text: str) -> str:
    return _SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3) or ''}***", text)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {"ts": round(time.time(), 3), "level": record.levelname, "logger": record.name,
                 "msg": scrub(record.getMessage())}
        for key, value in vars(record).items():
            if key not in _STD and not key.startswith("_"):
                entry[key] = scrub(str(value)) if isinstance(value, str) else value
        if record.exc_info:
            entry["exc"] = scrub(self.formatException(record.exc_info))
        return json.dumps(entry, default=str)


def setup(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # uvicorn access logs would include query strings; keep them off.
    logging.getLogger("uvicorn.access").disabled = True
