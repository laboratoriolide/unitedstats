"""Work that callers share, and work that runs side by side."""

import asyncio
from collections.abc import Callable, Coroutine, Sequence
from contextvars import ContextVar
from typing import Any

# Downloads one call runs at the same time. More would burden the agency.
PARALLEL = 4

# The time limit of the tool call that is running, if it has one.
tool_limit: ContextVar[asyncio.Timeout | None] = ContextVar("tool_limit", default=None)
# Work under way, by loop and key, with how many callers wait for each.
_running: dict[tuple[Any, ...], tuple[asyncio.Task[Any], list[None]]] = {}


def spent_limit(error: asyncio.CancelledError) -> asyncio.Timeout | None:
    """The tool limit that caused this cancellation. None if the caller just left."""
    if error.args and isinstance(error.args[0], asyncio.Timeout):
        return error.args[0]
    limit = tool_limit.get()
    return limit if limit and limit.expired() else None


async def once[T](
    key: tuple[Any, ...], work: Callable[[], Coroutine[Any, Any, T]]
) -> T:
    """Do `work`, or wait for the caller already doing it. An error reaches them all."""
    full_key = (asyncio.get_running_loop(), *key)

    async def run() -> T:
        # The work outlives the call that started it, if others wait for it.
        tool_limit.set(None)
        return await work()

    def done(task: asyncio.Task[T]) -> None:
        if full_key in _running and _running[full_key][0] is task:
            del _running[full_key]

    if full_key not in _running:
        task = asyncio.create_task(run())
        _running[full_key] = (task, [])
        task.add_done_callback(done)
    task, waiting = _running[full_key]
    waiting.append(None)
    reason = None
    try:
        # One caller giving up must not end the work for the others.
        return await asyncio.shield(task)
    except asyncio.CancelledError as exc:
        reason = spent_limit(exc)
        raise
    finally:
        waiting.pop()
        if not waiting and not task.done():
            _running.pop(full_key, None)
            task.cancel(reason)


async def together[T](
    calls: Sequence[Callable[[], Coroutine[Any, Any, T]]],
) -> list[T]:
    """The results in order. At most PARALLEL run at once; the first error ends all."""
    gate = asyncio.Semaphore(PARALLEL)

    async def one(call: Callable[[], Coroutine[Any, Any, T]]) -> T:
        async with gate:
            return await call()

    tasks = [asyncio.create_task(one(call)) for call in calls]
    try:
        return await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
