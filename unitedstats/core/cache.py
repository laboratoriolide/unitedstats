"""In-memory cache with a time limit, to spare the publisher's daily allowance."""

import time
from typing import Any

_store: dict[str, tuple[float, Any]] = {}


def get(key: str) -> Any | None:
    entry = _store.get(key)
    if entry is None or entry[0] < time.monotonic():
        return None
    return entry[1]


def put(key: str, value: Any, ttl_seconds: float, max_entries: int = 500) -> None:
    # Drop the oldest entry once full (dicts keep insertion order).
    if len(_store) >= max_entries:
        _store.pop(next(iter(_store)))
    _store[key] = (time.monotonic() + ttl_seconds, value)


def clear() -> None:
    _store.clear()
