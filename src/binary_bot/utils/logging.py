"""Structured logging for Binary Bot.

Categories are carried in the ``category`` attribute so diagnostics and the GUI
can filter by subsystem. Log files rotate by size. Secrets are never logged:
a redaction filter masks values that look like credentials or connection
strings.
"""

from __future__ import annotations

import logging
import logging.handlers
import re
import sys
import threading
from pathlib import Path
from typing import Any

LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(category)-12s | %(threadName)-12s | "
    "%(name)s | %(message)s"
)
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Categories (also used by diagnostics).
CAT_LIFECYCLE = "lifecycle"
CAT_MT5 = "mt5"
CAT_MARKET = "market"
CAT_SYNC = "sync"
CAT_STRATEGY = "strategy"
CAT_SIGNAL = "signal"
CAT_DB = "db"
CAT_GUI = "gui"
CAT_PERF = "perf"
CAT_ERROR = "error"
CAT_RESEARCH = "research"

_SECRET_PATTERNS = [
    re.compile(r"(password|passwd|pwd)\s*[=:]\s*\S+", re.IGNORECASE),
    re.compile(r"(token|api[_-]?key|secret)\s*[=:]\s*\S+", re.IGNORECASE),
    re.compile(r"(login|account)\s*[=:]\s*\d{6,}", re.IGNORECASE),
]


class CategoryFilter(logging.Filter):
    """Injects a default ``category`` and redacts likely secrets."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.category = getattr(record, "category", "app")
        record.threadName = record.threadName or threading.current_thread().name
        message = record.getMessage()
        for pattern in _SECRET_PATTERNS:
            message = pattern.sub(lambda m: m.group(0).split("=")[0].split(":")[0] + "=[REDACTED]", message)
        record.msg = message
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    """Machine-readable formatter used for the diagnostics export."""

    def format(self, record: logging.LogRecord) -> str:
        import json

        payload = {
            "time": self.formatTime(record, DATE_FORMAT),
            "level": record.levelname,
            "category": getattr(record, "category", "app"),
            "logger": record.name,
            "thread": record.threadName,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(
    *,
    level: int | str = logging.INFO,
    log_dir: Path | None = None,
    max_bytes: int = 5 * 1024 * 1024,
    backup_count: int = 5,
    console: bool = True,
    json_file: bool = False,
) -> logging.Logger:
    """Configure the root application logger exactly once.

    Returns the ``binary_bot`` logger.
    """
    root = logging.getLogger("binary_bot")
    if getattr(root, "_binary_bot_configured", False):
        root.setLevel(level if isinstance(level, int) else logging.getLevelName(level))
        return root

    root.setLevel(level if isinstance(level, int) else logging.getLevelName(level))
    root.propagate = False
    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)
    category_filter = CategoryFilter()

    if console:
        console_handler = logging.StreamHandler(stream=sys.stderr)
        console_handler.setFormatter(formatter)
        console_handler.addFilter(category_filter)
        root.addHandler(console_handler)

    if log_dir is not None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_dir / "binary_bot.log",
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(category_filter)
        root.addHandler(file_handler)

        if json_file:
            json_handler = logging.handlers.RotatingFileHandler(
                log_dir / "binary_bot.json.log",
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            json_handler.setFormatter(JsonFormatter())
            json_handler.addFilter(category_filter)
            root.addHandler(json_handler)

    root._binary_bot_configured = True  # type: ignore[attr-defined]
    return root


def get_logger(name: str, category: str = "app") -> logging.Logger:
    """Return a child logger that automatically sets ``category``."""
    logger = logging.getLogger(f"binary_bot.{name}" if not name.startswith("binary_bot") else name)

    class _Adapter(logging.LoggerAdapter):
        def process(self, msg: str, kwargs: Any) -> tuple[str, Any]:
            kwargs.setdefault("extra", {})
            kwargs["extra"]["category"] = category
            return msg, kwargs

    return _Adapter(logger, {})  # type: ignore[return-value]


def set_level(level: int | str) -> None:
    logger = logging.getLogger("binary_bot")
    logger.setLevel(level if isinstance(level, int) else logging.getLevelName(level))
