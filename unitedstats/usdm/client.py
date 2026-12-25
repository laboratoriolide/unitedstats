"""Reads the weekly statistics of the U.S. Drought Monitor's data service.

An answer has a row per place and week. Its columns None and D0 to D4 mean "this level
or worse" or "this level alone", according to the `statisticsType` of the request.
"""

import csv
import io
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_page
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together
from unitedstats.usdm import constants, places
from unitedstats.usdm.constants import (
    FIRST_MAP,
    FORMATS,
    LEVELS,
    MEASURES,
    Counting,
    Level,
    Measure,
    columns,
)
from unitedstats.usdm.places import Place
from unitedstats.usdm.schemas import (
    DroughtRanking,
    DroughtResult,
    DroughtWeek,
    PlaceDrought,
    RankedPlace,
)

Frequency = Literal["week", "year"]
Order = Literal["highest", "lowest"]
# A new map comes out on Thursday at 8:30 a.m. Eastern.
RELEASE = time(8, 30)

SMALL_AREAS = (
    "The authors do not recommend the map to infer specifics about local conditions. A "
    "small county often jumps between 0 and 100."
)
PEOPLE = (
    "People are rough estimates: they are spread evenly over each county and come from "
    "the 2010 census, so they fall short of today's population. Round them. Percents "
    "of people do not add up to exactly 100."
)
TWO_NATIONS = (
    "Say which area a national figure is for: the whole country, with Alaska, Hawaii "
    "and Puerto Rico, or the lower 48 states, which the news often calls 'the US'."
)
BY_YEAR = (
    "One week per year: the one with the largest part in drought (D1 or worse). It is "
    "not a yearly average, and the first and last years may be incomplete."
)


class Row(NamedTuple):
    key: str
    county: str
    day: date
    # None, D0, D1, D2, D3, D4.
    values: tuple[float, ...]


class Table(NamedTuple):
    rows: list[Row]
    url: str
    retrieved_at: datetime
    cached: bool = False


def today() -> date:
    return datetime.now(cache.EASTERN).date()


def request_url(
    service: str,
    areas: Iterable[str],
    measure: Measure,
    counting: Counting,
    start: date,
    end: date,
) -> str:
    call = f"GetDroughtSeverityStatisticsBy{MEASURES[measure][0]}"
    return (
        f"{constants.API}/{service}/{call}?aoi={','.join(areas)}"
        f"&startdate={start.month}/{start.day}/{start.year}"
        f"&enddate={end.month}/{end.day}/{end.year}"
        f"&statisticsType={FORMATS[counting]}"
    )


def parse(content: bytes, counting: Counting) -> list[Row]:
    rows = []
    try:
        for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
            if row["StatisticFormatID"] != FORMATS[counting]:
                raise ValueError("it counts the levels in the other way")
            # An empty cell stops here: it must not pass for a zero.
            values = [float(row[name].replace(",", "")) for name in ("None", *LEVELS)]
            key = (
                row.get("FIPS") or row.get("StateAbbreviation") or row["AreaOfInterest"]
            )
            county = f"{row['County']}, {row['State']}" if "FIPS" in row else ""
            day = datetime.strptime(row["MapDate"], "%Y%m%d").date()
            rows.append(Row(key, county, day, tuple(values)))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise UpstreamError(
            f"The Drought Monitor's data have an unexpected layout: {exc}."
        ) from exc
    return rows


async def load(url: str, counting: Counting) -> Table:
    async def read() -> Table:
        # Without a match the service sends an empty answer, which is not an error.
        page = await get_page(url)
        return Table(parse(page.content, counting), url, page.retrieved_at)

    table, cached = await cache.load(url, read, cache.until_release(RELEASE))
    return table._replace(cached=cached)


# Dates


def check_dates(start: date | None, end: date | None) -> tuple[date, date]:
    """The days to ask for, so that the maps are those dated from start to end.

    The service gives every map in force on some of the days. A range starts at its
    first Tuesday, or it would bring the map of the week before.
    """
    now = today()
    if start and end and start > end:
        raise InvalidInput("start_date is after end_date.")
    if start and start > now:
        raise InvalidInput("start_date is in the future. The map is not a forecast.")
    last = min(end or now, now)
    if last < FIRST_MAP:
        raise NotFound(f"The first drought map is of {FIRST_MAP}.")
    first = max(start or last - timedelta(days=constants.DEFAULT_DAYS), FIRST_MAP)
    tuesday = first + timedelta(days=(1 - first.weekday()) % 7)
    return (tuesday if tuesday <= last else first), last


def check_day(day: date | None) -> tuple[date, date]:
    """Days that hold the map in force on `day`, or the newest one."""
    now = today()
    if day and day > now:
        raise InvalidInput("date is in the future. The map is not a forecast.")
    if day and day < FIRST_MAP:
        raise NotFound(f"The first drought map is of {FIRST_MAP}.")
    # On Tuesday and Wednesday the newest map is still last week's.
    return (day, day) if day else (now - timedelta(days=7), now)


# Places


async def find_places(names: list[str]) -> list[Place]:
    wanted = list(dict.fromkeys(name.strip() for name in names if name.strip()))
    if not 1 <= len(wanted) <= constants.MAX_PLACES:
        raise InvalidInput(f"Give 1 to {constants.MAX_PLACES} places.")

    async def find(name: str) -> Place:
        if found := places.area(name):
            return found
        if places.is_fips(name):
            return places.county(name)
        county, inside = places.split_county(name)
        table = await load(county_url(inside, *check_day(None)), "or_worse")
        known = {row.key: places.county(row.key, row.county) for row in table.rows}
        return places.pick_county(county, inside, known.values())

    found = await together([lambda name=name: find(name) for name in wanted])
    return list({place.place_id: place for place in found}.values())


def county_url(inside: Place | None, start: date, end: date) -> str:
    """Every county of a state, or of all of them."""
    states = [inside] if inside else places.STATE_PLACES
    letters = [place.key for place in states]
    return request_url(
        "CountyStatistics", letters, "area_percent", "or_worse", start, end
    )


def requests(
    chosen: list[Place], measure: Measure, counting: Counting, start: date, end: date
) -> list[str]:
    """One address for each kind of place. The service takes several at once."""
    groups: defaultdict[str, list[str]] = defaultdict(list)
    for place in chosen:
        groups[place.service].append(place.aoi)
    if len(groups["USStatistics"]) > 1:
        # It takes one name here, and "us" stands for both.
        groups["USStatistics"] = ["us"]
    return [
        request_url(service, areas, measure, counting, start, end)
        for service, areas in groups.items()
        if areas
    ]


# Results


def cite(days: Iterable[date], tables: list[Table]) -> str:
    first, last = min(found := list(days)), max(found)
    maps = f"map of {last}" if first == last else f"maps of {first} to {last}"
    return (
        f"{constants.NOTICE} U.S. Drought Monitor, {maps}, "
        f"retrieved {tables[0].retrieved_at.astimezone(UTC):%Y-%m-%d}."
    )


def provenance(tables: list[Table], limits: str | None) -> list[Provenance]:
    return [
        Provenance(
            source="usdm-data-services",
            url=table.url,
            queried_at=table.retrieved_at,
            cached=table.cached,
            limits=limits,
            licence=constants.LICENCE,
            notice=constants.NOTICE,
        )
        for table in tables
    ]


def severity(row: Row) -> tuple[float, ...]:
    """Drought (D1 or worse) first, then the worse levels, then dryness."""
    return (*row.values[2:], row.values[1])


def worst_of_each_year(rows: list[Row]) -> list[Row]:
    years: dict[int, Row] = {}
    for row in sorted(rows, key=lambda row: row.day):
        best = years.get(row.day.year)
        if best is None or severity(row) > severity(best):
            years[row.day.year] = row
    return list(years.values())


def show(row: Row, measure: Measure, counting: Counting) -> dict[str, float]:
    # The service gives hundredths of a person.
    values = [round(v) if measure == "people" else v for v in row.values]
    return dict(zip(columns(counting), values, strict=True))


def check_counting(frequency: Frequency, counting: Counting) -> None:
    if frequency == "year" and counting == "only":
        raise InvalidInput("frequency year goes with counting or_worse.")


async def get_drought(
    names: list[str] | None,
    start_date: date | None,
    end_date: date | None,
    frequency: Frequency,
    measure: Measure,
    counting: Counting,
) -> DroughtResult:
    check_counting(frequency, counting)
    start, end = check_dates(start_date, end_date)
    chosen = await find_places(names or ["US", "CONUS"])
    urls = requests(chosen, measure, counting, start, end)
    tables = await together([lambda url=url: load(url, counting) for url in urls])
    rows: defaultdict[str, list[Row]] = defaultdict(list)
    for table in tables:
        for row in table.rows:
            rows[row.key].append(row)

    results, warnings = [], []
    for place in chosen:
        found = rows[place.key]
        if not found:
            warnings.append(f"There are no figures for {place.name} then.")
            continue
        if frequency == "year":
            found = worst_of_each_year(found)
        found = sorted(found, key=lambda row: row.day, reverse=True)
        weeks = [
            DroughtWeek(map_date=f"{r.day}", values=show(r, measure, counting))
            for r in found
        ]
        name = found[0].county or place.name
        results.append(PlaceDrought(place_id=place.place_id, name=name, weeks=weeks))
    if not results:
        raise NotFound(" ".join(warnings))
    total = sum(len(place.weeks) for place in results)
    if total > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is {total:,} weeks, over the limit of {constants.MAX_ROWS}. Ask for "
            "fewer places or dates, or for frequency 'year', which gives the worst week "
            "of each year."
        )
    if start_date and start_date < FIRST_MAP:
        warnings.append(f"The first map is of {FIRST_MAP}: say that nothing is older.")
    if frequency == "year":
        warnings.append(BY_YEAR)
    if any(place.service == "USStatistics" for place in chosen):
        warnings.append(TWO_NATIONS)
    if any(place.service == "CountyStatistics" for place in chosen):
        warnings.append(SMALL_AREAS)
    if measure != "area_percent":
        warnings.append(PEOPLE)
    days = [date.fromisoformat(w.map_date) for place in results for w in place.weeks]
    return DroughtResult(
        measure=measure,
        units=MEASURES[measure][1],
        levels=dict(LEVELS),
        places=results,
        warnings=warnings,
        citation=cite(days, tables),
        provenance=provenance(
            tables, f"At most {constants.MAX_ROWS} weeks per call, places together."
        ),
    )


def ranking_url(level: str, state: str | None, limit: int, day: date | None) -> str:
    if state and level != "county":
        raise InvalidInput("state goes with level county only.")
    if not 1 <= limit <= constants.MAX_RANKED:
        raise InvalidInput(f"limit goes from 1 to {constants.MAX_RANKED}.")
    start, end = check_day(day)
    if level == "county":
        return county_url(places.state(state) if state else None, start, end)
    codes = [place.aoi for place in places.STATE_PLACES]
    return request_url("StateStatistics", codes, "area_percent", "or_worse", start, end)


async def rank_places(
    level: str,
    state: str | None,
    at_least: Level,
    day: date | None,
    order: Order,
    limit: int,
) -> DroughtRanking:
    table = await load(ranking_url(level, state, limit, day), "or_worse")
    if not table.rows:
        raise NotFound("There is no drought map then.")
    newest = max(row.day for row in table.rows)
    found = [row for row in table.rows if row.day == newest]
    column = 1 + list(LEVELS).index(at_least)
    names = {place.key: place.name for place in places.STATE_PLACES}
    found.sort(key=lambda row: row.key)
    # Of places with the same share, the one with more of the worse levels goes first.
    found.sort(
        key=lambda row: (row.values[column], severity(row)), reverse=order == "highest"
    )
    values = [row.values[column] for row in found]
    rows = [
        RankedPlace(
            rank=values.index(row.values[column]) + 1,
            place_id=row.key,
            name=row.county or names[row.key],
            values=show(row, "area_percent", "or_worse"),
        )
        for row in found[:limit]
    ]
    warnings = []
    if left := values[limit:].count(values[min(limit, len(values)) - 1]):
        warnings.append(
            f"{left} more places have the same share as the last one listed. Say so, or "
            "ask for a larger limit."
        )
    if level == "county":
        warnings.append(SMALL_AREAS)
    else:
        warnings.append("The places are the 50 states, D.C. and Puerto Rico.")
    return DroughtRanking(
        map_date=f"{newest}",
        ranked_by=columns("or_worse")[column],
        units=MEASURES["area_percent"][1],
        levels=dict(LEVELS),
        places_ranked=len(found),
        places_with_any=sum(value > 0 for value in values),
        places_covered=sum(value == 100 for value in values),
        rows=rows,
        warnings=warnings,
        citation=cite([newest], [table]),
        provenance=provenance(
            [table], f"At most {constants.MAX_RANKED} places per call."
        ),
    )
