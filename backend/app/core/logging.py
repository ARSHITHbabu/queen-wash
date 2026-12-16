"""Structured logging with an in-memory ring buffer exposed on the diagnostics page."""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections import deque
from datetime import datetime, timezone

_RING: deque[dict] = deque(maxlen=500)
_LOCK = threading.Lock()

# Keys never written to logs even if passed in `extra`.
_REDACT = {"password", "token", "access_token", "secret", "authorization", "phone"}


class RingBufferHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        entry = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = logging.Formatter().formatException(record.exc_info).splitlines()[-1]
        with _LOCK:
            _RING.append(entry)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for k, v in getattr(record, "ctx", {}).items():
            payload[k] = "***" if k.lower() in _REDACT else v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", as_json: bool = False) -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    for h in list(root.handlers):
        if getattr(h, "_qw", False):
            root.removeHandler(h)
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(
        JsonFormatter() if as_json else logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    ring = RingBufferHandler(level="INFO")
    for h in (stream, ring):
        h._qw = True  # type: ignore[attr-defined]
        root.addHandler(h)
    logging.getLogger("uvicorn.access").setLevel("WARNING")


def recent_logs(limit: int = 200, min_level: str = "INFO") -> list[dict]:
    threshold = logging.getLevelName(min_level.upper())
    with _LOCK:
        items = [e for e in _RING if logging.getLevelName(e["level"]) >= threshold]
    return items[-limit:][::-1]
