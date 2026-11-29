"""Centralized logging configuration for SPROUT."""

from __future__ import annotations

import collections
import logging
import sys
from typing import Any

_recent_logs: collections.deque[dict[str, Any]] = collections.deque(maxlen=250)


class RingBufferLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            _recent_logs.append({
                "time": getattr(record, "asctime", ""),
                "level": record.levelname,
                "name": record.name,
                "message": record.getMessage(),
                "formatted": msg,
            })
        except Exception:
            pass


def get_recent_logs(limit: int = 100, level: str = "ALL") -> list[dict[str, Any]]:
    logs = list(_recent_logs)
    if level != "ALL":
        lvl_upper = level.upper()
        logs = [log for log in logs if log["level"] == lvl_upper]
    return logs[-limit:]


def setup_logging(level: str = "INFO") -> None:
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    formatter = logging.Formatter(fmt, datefmt="%H:%M:%S")

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Console handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(formatter)

    # Ring buffer handler for dashboard log viewer
    rbh = RingBufferLogHandler()
    rbh.setFormatter(formatter)

    root.handlers.clear()
    root.addHandler(ch)
    root.addHandler(rbh)

