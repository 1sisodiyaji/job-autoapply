"""In-memory log capture for the web UI pipeline viewer."""

from __future__ import annotations

import logging
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any

_MAX_LINES = 2000

_buffer: deque[dict[str, Any]] = deque(maxlen=_MAX_LINES)
_lock = threading.Lock()
_installed = False


class WebLogHandler(logging.Handler):
    """Capture log records into a ring buffer for /api/logs."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry = {
                "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": self.format(record),
            }
            with _lock:
                _buffer.append(entry)
        except Exception:
            self.handleError(record)


def install_web_logging() -> None:
    """Attach the web log handler to the root logger (idempotent)."""
    global _installed
    if _installed:
        return

    handler = WebLogHandler()
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter("%(message)s"))

    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    _installed = True


def get_logs(limit: int = 200, level: str | None = None) -> list[dict[str, Any]]:
    """Return the most recent log lines (newest last)."""
    with _lock:
        lines = list(_buffer)

    if level:
        level = level.upper()
        lines = [ln for ln in lines if ln["level"] == level]

    return lines[-limit:]


def clear_logs() -> None:
    """Clear the in-memory log buffer."""
    with _lock:
        _buffer.clear()
