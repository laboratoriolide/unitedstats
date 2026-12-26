"""Reads NClimDiv, NOAA's monthly climate of the nation, states and counties.

One line of a file holds a place's twelve months of one year. A series is kept in
hundredths of a degree or an inch, as whole numbers, so sums and ranks are exact.
"""

import asyncio
import io
import re
from array import array
from calendar import month_name
from collections.abc import Iterable
from datetime import datetime
from typing import Literal, NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.core.http import get_file
from unitedstats.core.models import Provenance
from unitedstats.noaa import constants, places
from unitedstats.noaa.constants import MEASURES, SEASONS, Level, MeasureName, Span
from unitedstats.noaa.places import Place
from unitedstats.noaa.schemas import (
    ClimateResult,
    Observation,
    PlaceClimate,
    RankedPlace,
    RankingResult,
    Reading,
)

RankBy = Literal["value", "departure", "percent_of_normal"]
Order = Literal["highest", "lowest"]
# (years back, month) of each month added up.
Months = tuple[tuple[int, int], ...]
MISSING = -32_768
COMPUTED = (
    "NOAA publishes the monthly values. UnitedStats computes seasons, years, normals, "
    "departures and ranks from them, the way NOAA's reports do. When years tie, NOAA "
    "counts the rank from the farther end in another way, so it can differ by the "
    "number of ties. Each value is an average over the whole area, not a reading of one station. NOAA revises the two "
    "newest years every month."
)
RANKED_NORMALS = (
    "Normals average 1901-2000, but 1925-2000 in Alaska and 1991-2020 in Hawaii, whose "
    "records also start later."
)
CONTIGUOUS = "The United States here is the 48 contiguous states, as in NOAA's reports."


class Series(NamedTuple):
    first_year: int
    values: array[int]  # hundredths, twelve per year

    def at(self, year: int, month: int) -> int | None:
        position = (year - self.first_year) * 12 + month - 1
        if not 0 <= position < len(self.values):
            return None
        value = self.values[position]
        return None if value == MISSING else value

    def years(self) -> range:
        return range(self.first_year, self.first_year + len(self.values) // 12)

    def newest(self) -> tuple[int, int]:
        """(year, month) of the last value."""
        for position in range(len(self.values) - 1, -1, -1):
            if self.values[position] != MISSING:
                return self.first_year + position // 12, position % 12 + 1
        raise UpstreamError("A series of the NOAA file has no values.")


class File(NamedTuple):
    series: dict[str, Series]
    url: str
    retrieved_at: datetime
    cached: bool = False


def parse(content: bytes, measure: MeasureName, counties: bool) -> dict[str, Series]:
    width = 5 if counties else 3
    # The state files add a division number, always 0, before the element.
    element = (b"" if counties else b"0") + MEASURES[measure].element.encode()
    year_at = width + len(element)
    # Missing months read -99.99 or -99.90, and -9.99 for precipitation.
    lowest = -999 if measure == "precipitation" else -9990
    found: dict[str, Series] = {}
    try:
        for line in io.BytesIO(content):
            if not line.strip():
                continue
            year = int(line[year_at : year_at + 4])
            months = [
                value if value > lowest else MISSING
                for value in map(int, line[year_at + 4 :].replace(b".", b"").split())
            ]
            if line[width:year_at] != element or len(months) != 12:
                raise ValueError("a line is not laid out as documented")
            code = line[:width].decode()
            series = found.get(code)
            if series is None:
                series = found[code] = Series(year, array("h"))
            if year != series.first_year + len(series.values) // 12:
                raise ValueError(f"the years of {code} are not in order")
            series.values.extend(months)
    except (OverflowError, ValueError) as exc:
        raise UpstreamError(f"The NOAA file has an unexpected layout: {exc}.") from exc
    if not found:
        raise UpstreamError("The NOAA file has an unexpected layout: it is empty.")
    return found


def file_url(measure: MeasureName, counties: bool, date: str) -> str:
    kind = "cy" if counties else "st"
    name = f"climdiv-{MEASURES[measure].file}{kind}-v1.0.0-{date}"
    return f"{constants.FILES}/{name}"


async def current_date() -> str:
    """The date in the names of the newest files."""
    known: str | None = cache.get(constants.DATE_FILE)
    if known:
        return known
    text = (await get_file(constants.DATE_FILE)).content.decode("ascii", "replace")
    date = text.strip()
    if not re.fullmatch(r"[0-9]{8}", date):
        raise UpstreamError(f"{constants.DATE_FILE} does not hold a date.")
    cache.put(constants.DATE_FILE, date, constants.CACHE_SECONDS)
    return date


async def load(measure: MeasureName, counties: bool) -> File:
    url = file_url(measure, counties, await current_date())

    async def read() -> File:
        try:
            download = await get_file(url)
        except NotFound as exc:
            raise UpstreamUnavailable(
                f"{url} does not exist: NOAA may be replacing its files. Try again "
                "later."
            ) from exc
        # The county file has 40 MB; keep the server free while it is read.
        series = await asyncio.to_thread(parse, download.content, measure, counties)
        return File(series, url, download.retrieved_at)

    file, cached = await cache.load(url, read, constants.CACHE_SECONDS)
    return file._replace(cached=cached)


async def load_counties() -> list[Place]:
    async def read() -> list[Place]:
        return places.parse_counties((await get_file(constants.COUNTY_NAMES)).content)

    known, _ = await cache.load(constants.COUNTY_NAMES, read, constants.CACHE_SECONDS)
    return known


# Figures


def half_up(total: int, count: int, step: int) -> int:
    """total / count, rounded to a multiple of `step`, halves up."""
    return (2 * total + count * step) // (2 * count * step) * step


def step(measure: MeasureName, code: str) -> int:
    """Hundredths in the last digit NOAA gives. Its ranks compare rounded values."""
    return 1 if measure == "precipitation" or code == constants.NATION else 10


def readings(
    series: Series, place: Place, measure: MeasureName, months: Months
) -> dict[int, Reading]:
    """The value of these months in every year, and how it compares with the others."""
    size = step(measure, place.code)
    count = 1 if measure == "precipitation" else len(months)
    totals: dict[int, int] = {}
    for year in series.years():
        parts = [series.at(year - back, month) for back, month in months]
        known = [part for part in parts if part is not None]
        if len(known) == len(months):
            totals[year] = half_up(sum(known), count, size)
    first, last = place.base
    base = [value for year, value in totals.items() if first <= year <= last]
    if not base:
        return {}
    normal = half_up(sum(base), len(base), size)
    everything = sorted(totals.values())
    lower = {value: n for n, value in reversed(list(enumerate(everything)))}
    lower_or_equal = {value: n for n, value in enumerate(everything, start=1)}
    percent = measure == "precipitation" and normal > 0
    return {
        year: Reading(
            value=value / 100,
            normal=normal / 100,
            departure=(value - normal) / 100,
            percent_of_normal=half_up(value * 1000, normal, 1) / 10
            if percent
            else None,
            rank_highest=1 + len(everything) - lower_or_equal[value],
            rank_lowest=1 + lower[value],
            tied=lower_or_equal[value] - lower[value] > 1,
            years_ranked=len(everything),
        )
        for year, value in totals.items()
    }


def check_span(span: Span, month: int | None) -> None:
    if month is not None and not 1 <= month <= 12:
        raise InvalidInput("month goes from 1 to 12.")
    if month is not None and span not in ("month", "year_to_date"):
        raise InvalidInput(f"Leave month out when span is {span}.")


def span_months(span: Span, month: int) -> Months:
    if span == "month":
        return ((0, month),)
    if span == "year_to_date":
        return tuple((0, m) for m in range(1, month + 1))
    return SEASONS[span]


def covers(months: Months) -> str:
    (back, first), (_, last) = months[0], months[-1]
    if first == last:
        return month_name[first]
    before = " of the year before" if back else ""
    return f"{month_name[first]}{before} to {month_name[last]}"


def _newest(files: Iterable[File]) -> tuple[int, int]:
    return min(next(iter(file.series.values())).newest() for file in files)


def _citation(measure: MeasureName, files: list[File]) -> str:
    names = ", ".join(file.url.rsplit("/", 1)[1] for file in files)
    return (
        "Source: NOAA National Centers for Environmental Information, Monthly U.S. "
        f"Climate Divisional Database (NClimDiv), {measure.replace('_', ' ')}, {names}, "
        f"doi:10.7289/V5M32STR, {constants.PAGE}, retrieved "
        f"{files[0].retrieved_at:%Y-%m-%d}."
    )


def _provenance(files: list[File], limits: str) -> list[Provenance]:
    return [
        Provenance(
            source="noaa-nclimdiv",
            url=file.url,
            queried_at=file.retrieved_at,
            cached=file.cached,
            limits=limits,
            licence=constants.LICENCE,
            notice=constants.NOTICE,
        )
        for file in files
    ]


def clean_places(names: list[str]) -> list[str]:
    cleaned = list(dict.fromkeys(name.strip() for name in names if name.strip()))
    if not 1 <= len(cleaned) <= constants.MAX_PLACES:
        raise InvalidInput(f"Give 1 to {constants.MAX_PLACES} places.")
    return cleaned


def check_years(start_year: int | None, end_year: int | None) -> None:
    if start_year and end_year and start_year > end_year:
        raise InvalidInput("start_year is after end_year.")


async def get_climate(
    names: list[str],
    measure: MeasureName,
    span: Span,
    month: int | None,
    start_year: int | None,
    end_year: int | None,
) -> ClimateResult:
    names = clean_places(names)
    check_span(span, month)
    check_years(start_year, end_year)
    found = [places.area(name) for name in names]
    if None in found:
        counties = await load_counties()
        found = [
            place or places.find_county(name, counties)
            for name, place in zip(names, found, strict=True)
        ]
    chosen = list({p.code: p for p in found if p}.values())
    files = {
        kind: await load(measure, kind)
        for kind in sorted({len(place.code) == 5 for place in chosen})
    }
    every_month = span == "month" and month is None
    newest_month = _newest(files.values())[1]
    spans = [
        span_months(span, m)
        for m in (range(1, 13) if every_month else [month or newest_month])
    ]

    results, warnings, total = [], [], 0
    for place in chosen:
        series = files[len(place.code) == 5].series.get(place.code)
        if series is None:
            raise NotFound(f"NOAA has no climate series for {place.name}.")
        observations = [
            Observation(
                period=f"{year}-{months[0][1]:02}" if span == "month" else str(year),
                **reading.model_dump(),
            )
            for months in spans
            for year, reading in readings(series, place, measure, months).items()
            if (not start_year or year >= start_year)
            and (not end_year or year <= end_year)
        ]
        observations.sort(key=lambda o: o.period, reverse=True)
        if not start_year and not end_year:
            observations = observations[: 13 if every_month else 10]
        if not observations:
            year, last = series.newest()
            warnings.append(
                f"No values for {place.name} then. Its months run from "
                f"{series.first_year}-01 to {year}-{last:02}."
            )
            continue
        total += len(observations)
        results.append(
            PlaceClimate(
                place_id=place.place_id,
                name=place.name,
                base_years="{}-{}".format(*place.base),
                observations=observations,
            )
        )
    if not results:
        raise NotFound(" ".join(warnings))
    if total > constants.MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is {total:,} values, over the limit of "
            f"{constants.MAX_OBSERVATIONS:,}. Ask for fewer places or years."
        )
    if len({place.base_years for place in results}) > 1:
        warnings.append(
            "The places have different base years, so do not compare their normals, "
            "departures or ranks."
        )
    if any(place.code == constants.NATION for place in chosen):
        warnings.append(CONTIGUOUS)
    used = list(files.values())
    return ClimateResult(
        measure=measure,
        description=MEASURES[measure].description,
        units=MEASURES[measure].units,
        span=span,
        covers="Each month" if every_month else covers(spans[0]),
        places=results,
        note=COMPUTED,
        warnings=warnings,
        citation=_citation(measure, used),
        provenance=_provenance(
            used, f"At most {constants.MAX_OBSERVATIONS:,} values per call."
        ),
    )


def check_ranking(
    level: Level,
    state: str | None,
    measure: MeasureName,
    span: Span,
    month: int | None,
    year: int | None,
    rank_by: RankBy,
    limit: int,
) -> Place | None:
    """The state whose counties are ranked, if one was named."""
    check_span(span, month)
    if state and level != "county":
        raise InvalidInput("state goes with level county only.")
    if rank_by == "percent_of_normal" and measure != "precipitation":
        raise InvalidInput("percent_of_normal is for precipitation only.")
    if span == "month" and year is not None and month is None:
        raise InvalidInput("Give the month too, from 1 to 12.")
    if not 1 <= limit <= constants.MAX_RANKED:
        raise InvalidInput(f"limit goes from 1 to {constants.MAX_RANKED}.")
    return places.state(state) if state else None


async def rank_places(
    level: Level,
    state: str | None,
    measure: MeasureName,
    span: Span,
    month: int | None,
    year: int | None,
    rank_by: RankBy,
    order: Order,
    limit: int,
) -> RankingResult:
    inside = check_ranking(level, state, measure, span, month, year, rank_by, limit)
    states = await load(measure, False)
    files = [states]
    group = places.STATE_PLACES
    if level == "county":
        files.append(await load(measure, True))
        group = [
            place
            for place in await load_counties()
            # NOAA files the District of Columbia under Maryland.
            if not inside
            or (place.code[:2] == inside.code[1:] and place.code != constants.DC_CODE)
        ]
    months = span_months(span, month or _newest(files)[1])

    def read(place: Place, file: File) -> dict[int, Reading]:
        series = file.series.get(place.code)
        return readings(series, place, measure, months) if series else {}

    nation = read(places.AREAS[0], states)
    chosen = year or max(nation)

    def read_all() -> list[tuple[Place, Reading]]:
        return [
            (place, reading)
            for place in group
            if (reading := read(place, files[-1]).get(chosen))
        ]

    # Thousands of counties take a second.
    found = await asyncio.to_thread(read_all)
    if not found:
        raise NotFound(f"NOAA has no values for {covers(months)} {chosen}.")

    def key(reading: Reading) -> float:
        value: float | None = getattr(reading, rank_by)
        return 0.0 if value is None else value if order == "lowest" else -value

    if rank_by == "percent_of_normal":
        found = [(p, r) for p, r in found if r.percent_of_normal is not None]
    found.sort(key=lambda entry: (key(entry[1]), entry[0].place_id))
    rows: list[RankedPlace] = []
    for position, (place, reading) in enumerate(found[:limit], start=1):
        same = rows and key(rows[-1]) == key(reading)
        rows.append(
            RankedPlace(
                rank=rows[-1].rank if same else position,
                place_id=place.place_id,
                name=place.name,
                **reading.model_dump(),
            )
        )
    return RankingResult(
        measure=measure,
        description=MEASURES[measure].description,
        units=MEASURES[measure].units,
        period=f"{chosen}-{months[0][1]:02}" if span == "month" else str(chosen),
        covers=covers(months),
        ranked_by=rank_by,
        order=order,
        places_ranked=len(found),
        places_at_record_high=sum(r.rank_highest == 1 for _, r in found),
        places_at_record_low=sum(r.rank_lowest == 1 for _, r in found),
        rows=rows,
        united_states=nation.get(chosen),
        note=f"{COMPUTED} {CONTIGUOUS} {RANKED_NORMALS}",
        citation=_citation(measure, files),
        provenance=_provenance(
            files, f"At most {constants.MAX_RANKED} places per call."
        ),
    )
