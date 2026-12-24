"""Download Census files and keep them, parsed, in memory for a few hours."""

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import NamedTuple
from zipfile import BadZipFile

import httpx

from unitedstats.census import constants
from unitedstats.core.errors import (
    NotFound,
    NotPublic,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.core.http import USER_AGENT, get_file
from unitedstats.core.models import Provenance

# A parsed file can take several megabytes, so few are kept.
MAX_FILES = 24
_files: OrderedDict[str, tuple[float, "Loaded"]] = OrderedDict()


class Loaded[T](NamedTuple):
    value: T
    url: str
    retrieved_at: datetime
    last_modified: datetime | None
    cached: bool = False

    def provenance(self, source: str, limits: str | None = None) -> Provenance:
        changed = (
            f"File last changed {self.last_modified:%Y-%m-%d}."
            if self.last_modified
            else None
        )
        return Provenance(
            source=source,
            url=self.url,
            queried_at=self.retrieved_at,
            cached=self.cached,
            limits=" ".join(part for part in (changed, limits) if part) or None,
            licence=constants.LICENCE,
            notice=constants.NOTICE,
        )


async def load[T](
    url: str,
    parse: Callable[[bytes], T],
    past_end: Callable[[bytes], bool] | None = None,
) -> Loaded[T]:
    """The parsed file. With `past_end`, reading stops at the first line it accepts."""
    hit = _files.get(url)
    if hit is not None and hit[0] > time.monotonic():
        _files.move_to_end(url)
        return hit[1]._replace(cached=True)
    if past_end is None:
        content, retrieved_at, last_modified = await get_file(url)
    else:
        content = await _first_lines(url, past_end)
        retrieved_at, last_modified = datetime.now(UTC), None
    try:
        # In a thread, so a large file does not hold up other callers.
        value = await asyncio.to_thread(parse, content)
    except (BadZipFile, LookupError, OSError, TypeError, ValueError) as exc:
        raise UpstreamError(f"{url} is not laid out as expected: {exc}") from exc
    loaded = Loaded(value, url, retrieved_at, last_modified)
    _files[url] = (time.monotonic() + constants.CACHE_SECONDS, loaded)
    while len(_files) > MAX_FILES:
        _files.popitem(last=False)
    return loaded


async def _first_lines(url: str, past_end: Callable[[bytes], bool]) -> bytes:
    kept: list[bytes] = []
    rest = b""
    try:
        async with (
            httpx.AsyncClient(
                timeout=60.0, headers={"User-Agent": USER_AGENT}
            ) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code == 404:
                raise NotFound(f"{url} does not exist (HTTP 404).")
            if response.status_code == 401:
                raise NotPublic(f"{url} is not open to the public (HTTP 401).")
            if response.status_code != 200:
                raise UpstreamUnavailable(
                    f"{url} answered HTTP {response.status_code}."
                )
            async for chunk in response.aiter_bytes():
                *lines, rest = (rest + chunk).split(b"\n")
                for line in lines:
                    if past_end(line):
                        return b"\n".join(kept)
                    kept.append(line)
    except httpx.TransportError as exc:
        raise UpstreamUnavailable(f"Could not reach {url}: {exc}") from exc
    if rest and not past_end(rest):
        kept.append(rest)
    return b"\n".join(kept)


def clear() -> None:
    _files.clear()
