"""Download Census files and keep them, parsed, in memory for a few hours."""

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import NamedTuple
from zipfile import BadZipFile

from unitedstats.census import constants
from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import PastEnd, get_file, get_lines
from unitedstats.core.models import Provenance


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
    past_end: PastEnd | None = None,
    keep_seconds: float = constants.CACHE_SECONDS,
) -> Loaded[T]:
    """The parsed file. With `past_end`, reading stops at the first line it accepts."""

    async def read() -> Loaded[T]:
        content, retrieved_at, last_modified = await (
            get_lines(url, past_end) if past_end else get_file(url)
        )
        try:
            # In a thread, so a large file does not hold up other callers.
            value = await asyncio.to_thread(parse, content)
        except (BadZipFile, LookupError, OSError, TypeError, ValueError) as exc:
            raise UpstreamError(f"{url} is not laid out as expected: {exc}") from exc
        return Loaded(value, url, retrieved_at, last_modified)

    loaded, cached = await cache.load(url, read, keep_seconds)
    return loaded._replace(cached=cached)
