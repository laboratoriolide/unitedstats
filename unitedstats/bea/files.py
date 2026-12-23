"""Downloads, kept in memory until the next release time. The largest is 37 MB."""

from datetime import UTC, datetime, timedelta

from unitedstats.bea import constants
from unitedstats.core import cache
from unitedstats.core.http import Download, get_file
from unitedstats.core.models import Provenance


def seconds_to_refresh(now: datetime) -> float:
    refresh = now.replace(
        hour=constants.REFRESH_HOUR_UTC, minute=0, second=0, microsecond=0
    )
    if refresh <= now:
        refresh += timedelta(days=1)
    return (refresh - now).total_seconds()


async def fetch(url: str) -> tuple[Download, bool]:
    """The file, and whether it came from the cache."""
    hit: Download | None = cache.get(url)
    if hit is not None:
        return hit, True
    file = await get_file(url)
    cache.put(url, file, seconds_to_refresh(datetime.now(UTC)))
    return file, False


def provenance(url: str, file: Download, cached: bool) -> Provenance:
    return Provenance(
        source="bea-published-files",
        url=url,
        queried_at=file.retrieved_at,
        cached=cached,
        licence=constants.LICENCE,
    )
