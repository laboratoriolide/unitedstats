"""In-memory cache with a time limit, to spare the publisher's daily allowance.

It holds everything the server keeps, so its size limit bounds the server's memory.
"""

import sys
import time
from collections import OrderedDict
from typing import Any, NamedTuple

MAX_ENTRIES = 2_000
# Items of a long container that are measured. The rest are assumed to be like them.
SAMPLE = 30


class Entry(NamedTuple):
    expires: float
    value: Any
    size: int


# The least recently used entry comes first.
_store: OrderedDict[str, Entry] = OrderedDict()
_total = 0
_max_bytes = 256 * 1024**2


def set_limit(megabytes: int) -> None:
    global _max_bytes
    _max_bytes = megabytes * 1024**2


def approximate_size(value: Any) -> int:
    """Rough bytes `value` takes, enough to tell 2 KB from 50 MB.

    A long container is measured from a sample of its items, so a large file does not
    take long to measure.
    """
    seen: set[int] = set()

    def measure(item: Any) -> float:
        if id(item) in seen or isinstance(item, type):
            return 0
        seen.add(id(item))
        if isinstance(item, dict):
            parts: list[Any] = [*item.keys(), *item.values()]
        elif isinstance(item, (list, tuple, set, frozenset)):
            parts = list(item)
        elif hasattr(item, "__dict__"):
            parts = list(vars(item).values())
        else:
            slots = getattr(type(item), "__slots__", ())
            names = (slots,) if isinstance(slots, str) else slots
            parts = [getattr(item, name, None) for name in names]
        step = len(parts) // SAMPLE if len(parts) > 3 * SAMPLE else 1
        chosen = parts[::step]
        inside = sum(map(measure, chosen))
        return sys.getsizeof(item, 64) + inside * len(parts) / max(1, len(chosen))

    return round(measure(value))


def _drop(key: str) -> None:
    global _total
    _total -= _store.pop(key).size


def get(key: str) -> Any | None:
    entry = _store.get(key)
    if entry is None:
        return None
    if entry.expires < time.monotonic():
        _drop(key)
        return None
    _store.move_to_end(key)
    return entry.value


def put(key: str, value: Any, ttl_seconds: float) -> None:
    global _total
    if key in _store:
        _drop(key)
    size = approximate_size(value)
    if size > _max_bytes:
        return
    now = time.monotonic()
    if _total + size > _max_bytes:
        for old in [k for k, entry in _store.items() if entry.expires < now]:
            _drop(old)
    while _store and (_total + size > _max_bytes or len(_store) >= MAX_ENTRIES):
        _drop(next(iter(_store)))
    _store[key] = Entry(now + ttl_seconds, value, size)
    _total += size


def clear() -> None:
    global _total
    _store.clear()
    _total = 0
