from collections.abc import Awaitable, Callable, Iterable

from unitedstats.answer_check.schemas import Reading, ReadSeries, Wanted
from unitedstats.core.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.core.models import Provenance

ReadOne = Callable[[str, Wanted], Awaitable[tuple[ReadSeries, list[Provenance]]]]


async def read_each(wanted: dict[str, Wanted], read_one: ReadOne) -> Reading:
    """Read the series one by one, so that a bad ID does not spoil the others."""
    reading = Reading({}, [], {}, {})
    for series_id, periods in wanted.items():
        try:
            series, provenance = await read_one(series_id, periods)
        except (InvalidInput, NotFound) as exc:
            reading.errors[series_id] = str(exc)
        except (UpstreamError, UpstreamUnavailable) as exc:
            reading.unavailable[series_id] = str(exc)
        else:
            reading.series[series_id] = series
            known = {p.url for p in reading.provenance}
            reading.provenance.extend(p for p in provenance if p.url not in known)
    return reading


def pick(name: str, options: Iterable[str], what: str) -> str:
    """The option as the source writes it, whatever the case of the name."""
    known = {option.lower(): option for option in options}
    if name.strip().lower() not in known:
        raise InvalidInput(
            f"There is no {what} {name!r}. Use: {'; '.join(known.values())}."
        )
    return known[name.strip().lower()]


def split_id(series_id: str, parts: int, form: str) -> list[str]:
    """The parts of an ID. The last one is a name, and may hold a slash itself."""
    found = [p.strip() for p in series_id.split("/", parts - 1)]
    if len(found) != parts or not all(found):
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {form}.")
    return found
