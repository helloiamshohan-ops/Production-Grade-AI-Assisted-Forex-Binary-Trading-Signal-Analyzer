"""Small, dependency-free helper utilities."""

from __future__ import annotations

import hashlib
import math
import os
import uuid
from collections.abc import Iterable, Sequence
from typing import TypeVar

T = TypeVar("T")


def new_id(prefix: str = "") -> str:
    """Return a unique identifier, optionally prefixed."""
    token = uuid.uuid4().hex[:16]
    return f"{prefix}{token}" if prefix else token


def stable_hash(*parts: object, length: int = 12) -> str:
    """Deterministic hash used for event idempotency keys."""
    payload = "|".join(str(p) for p in parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:length]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def is_finite_number(value: object) -> bool:
    try:
        return math.isfinite(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def safe_float(value: object, default: float = 0.0) -> float:
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def chunked(items: Sequence[T], size: int) -> Iterable[Sequence[T]]:
    if size <= 0:
        raise ValueError("size must be positive")
    for index in range(0, len(items), size):
        yield items[index : index + size]


def truncate(value: str, limit: int = 200) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


def human_bytes(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def short_uuid() -> str:
    return uuid.uuid4().hex[:8]


def is_windows() -> bool:
    return os.name == "nt"
