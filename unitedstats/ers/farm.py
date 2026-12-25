"""Farm Income and Wealth Statistics: one zipped CSV file per release.

The file is 110 MB unzipped, so the zip is kept and read row by row at each call.
"""

import asyncio
import csv
import io
import re
import zipfile
from collections.abc import Iterator
from datetime import datetime
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.ers import constants
from unitedstats.ers.constants import (
    DEFAULT_YEARS,
    FARM_FILES,
    FARM_HEADLINES,
    FARM_PAGE,
    FARM_UNITS,
    MAX_OBSERVATIONS,
    MAX_SERIES,
    NATION,
    STATES,
)
from unitedstats.ers.files import (
    File,
    check_years,
    links_on,
    load,
    place_name,
    provenance,
    resolve_places,
)
from unitedstats.ers.schemas import (
    FarmObservation,
    FarmResult,
    FarmSearchResult,
    FarmSeries,
    FarmSeriesInfo,
)

COLUMNS = (
    "Year",
    "State",
    "artificialKey",
    "VariableDescriptionTotal",
    "Amount",
    "unit_desc",
    "ChainType_GDP_Deflator",
)


class Row(NamedTuple):
    year: int
    state: str
    series_id: str
    title: str
    value: float
    units: str
    # GDP price index of the year, 100 in the newest year. None before 1929.
    deflator: float | None


class Info(NamedTuple):
    title: str
    units: str
    years: tuple[int, int] | None
    state_years: tuple[int, int] | None


class Catalogue(NamedTuple):
    series: dict[str, Info]
    # The last year with state figures. ERS makes no state forecasts, and publishes
    # a year's first national and state estimates together, so later years are forecasts.
    last_estimate: int


def series_id(key: str, state: str) -> str:
    """'FIAUSNTFI--P' -> 'FIANTFI--P': the key without its state."""
    if key[3:5] != state:
        raise ValueError(f"key {key!r} does not hold the state {state!r}")
    return key[:3] + key[5:]


def rows(
    content: bytes, ids: set[str] | None = None, states: set[str] | None = None
) -> Iterator[Row]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            (member,) = [n for n in archive.namelist() if n.lower().endswith(".csv")]
            with archive.open(member) as file:
                # cp1252, with no-break spaces after some units.
                reader = csv.reader(io.TextIOWrapper(file, "cp1252", newline=""))
                header = next(reader)
                year, state, key, title, amount, unit, deflator = map(
                    header.index, COLUMNS
                )
                for row in reader:
                    if states is not None and row[state] not in states:
                        continue
                    name = series_id(row[key], row[state])
                    if ids is not None and name not in ids:
                        continue
                    units = FARM_UNITS[row[unit].strip()]
                    yield Row(
                        int(row[year]),
                        row[state],
                        name,
                        re.sub(r"\s+(?=,|\s)", "", row[title]).strip(),
                        float(row[amount]),
                        "Ratio" if name in constants.RATIO_SERIES else units,
                        float(row[deflator]) if row[deflator] else None,
                    )
    except (zipfile.BadZipFile, StopIteration, ValueError, KeyError, IndexError) as exc:
        raise UpstreamError(
            f"The ERS farm income file has an unexpected layout: {exc!r}"
        ) from exc


def _wider(span: tuple[int, int] | None, year: int) -> tuple[int, int]:
    return (min(span[0], year), max(span[1], year)) if span else (year, year)


def read_catalogue(content: bytes) -> Catalogue:
    found: dict[str, Info] = {}
    for row in rows(content):
        info = found.get(row.series_id) or Info(row.title, row.units, None, None)
        if row.state == "US":
            info = info._replace(years=_wider(info.years, row.year))
        else:
            info = info._replace(state_years=_wider(info.state_years, row.year))
        found[row.series_id] = info
    ends = [info.state_years[1] for info in found.values() if info.state_years]
    if not ends:
        raise UpstreamError("The ERS farm income file has no state figures.")
    return Catalogue(found, max(ends))


def release_date(name: str) -> datetime:
    return datetime.strptime(name.removesuffix("-release.zip"), "%B-%d-%Y")


async def _load() -> tuple[File, Catalogue]:
    links = await links_on(FARM_PAGE, FARM_FILES)
    file = await load(max(links, key=lambda link: release_date(link.name)))
    key = f"catalogue {file.link.url}"
    catalogue: Catalogue | None = cache.get(key)
    if catalogue is None:
        catalogue = await asyncio.to_thread(read_catalogue, file.content)
        cache.put(key, catalogue, constants.CACHE_SECONDS)
    return file, catalogue


def _span(years: tuple[int, int]) -> str:
    return f"{years[0]}-{years[1]}"


def _words(text: str) -> set[str]:
    return {w.removesuffix("s") for w in re.findall(r"[a-z]+", text.lower())}


async def search(query: str) -> FarmSearchResult:
    _, catalogue = await _load()
    words = _words(query) - {"value", "of", "the", "in", "by"}
    ranked = []
    for name, info in catalogue.series.items():
        headline = FARM_HEADLINES.get(name)
        text = _words(f"{name} {info.title} {headline or ''}")
        score = len(words & text)
        if score or (not words and headline):
            last = max(span[1] for span in (info.years, info.state_years) if span)
            order = (
                -score,
                last < catalogue.last_estimate,
                headline is None,
                not re.search(r", all$|^Net|^Gross", info.title),
                len(info.title),
            )
            ranked.append((order, name, info))
    ranked.sort(key=lambda entry: entry[0])
    return FarmSearchResult(
        matches=[
            FarmSeriesInfo(
                series_id=name,
                title=info.title,
                units=info.units,
                years=_span(info.years) if info.years else "none",
                state_years=_span(info.state_years) if info.state_years else None,
            )
            for _, name, info in ranked[: constants.MAX_MATCHES]
        ],
        note=(
            f"At most {constants.MAX_MATCHES} matches. An empty query lists the "
            "headlines. Farms have two income measures: net cash income counts cash "
            "in and out; net farm income also counts inventories, depreciation and "
            "the rental value of farm homes."
        ),
    )


def resolve_series(series_ids: list[str]) -> list[str]:
    names = list(dict.fromkeys(name.strip().upper() for name in series_ids))
    if not 1 <= len(names) <= MAX_SERIES:
        raise InvalidInput(f"Give 1 to {MAX_SERIES} series IDs.")
    for name in names:
        if not re.fullmatch(r"[A-Z0-9-]{10}", name):
            raise InvalidInput(
                f"{name!r} is not a farm series ID. Find one with "
                "ers_search_farm_series."
            )
    return names


async def get_series(
    series_ids: list[str],
    places: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    constant_dollars: bool = False,
) -> FarmResult:
    names = resolve_series(series_ids)
    codes = resolve_places(places or [NATION])
    check_years(start_year, end_year)
    file, catalogue = await _load()
    unknown = [name for name in names if name not in catalogue.series]
    if unknown:
        raise NotFound(
            f"ERS has no farm series {', '.join(unknown)}. Find one with "
            "ers_search_farm_series."
        )
    # Every state at once is a ranking, which takes one year.
    ranking = set(STATES.values()) <= set(codes)
    newest = catalogue.last_estimate if set(codes) != {"US"} else None
    last = end_year or newest or catalogue.last_estimate + 2
    first = start_year or last - (0 if ranking else DEFAULT_YEARS - 1)
    found = await asyncio.to_thread(
        lambda: [
            row
            for row in rows(file.content, set(names), set(codes))
            if first <= row.year <= last
        ]
    )
    if not found:
        spans = "; ".join(
            f"{name}: national {_span(i.years) if i.years else 'none'}, "
            f"states {_span(i.state_years) if i.state_years else 'none'}"
            for name, i in ((n, catalogue.series[n]) for n in names)
        )
        raise NotFound(f"No figures for those places and years. Years: {spans}.")
    if len(found) > MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is {len(found):,} values, over the limit of {MAX_OBSERVATIONS:,}. "
            "Ask for fewer years, places or series."
        )

    grouped: dict[tuple[str, str], list[Row]] = {}
    for row in found:
        grouped.setdefault((row.series_id, row.state), []).append(row)
    base = (
        max((row.year for row in found if row.deflator == 100), default=None)
        or release_date(file.link.name).year
    )
    result = []
    for name in names:
        group = [
            _series(grouped[name, code], code, catalogue, constant_dollars, base)
            for code in codes
            if (name, code) in grouped
        ]
        if ranking:
            group.sort(key=lambda s: -s.observations[0].value)
        result += group

    warnings = []
    missing = [
        f"{name} in {place_name(code)}"
        for name in names
        for code in codes
        if (name, code) not in grouped and code != "DC"
    ]
    if missing:
        more = f" and {len(missing) - 10} more" if len(missing) > 10 else ""
        warnings.append(
            f"No figures from {first} to {last} for {', '.join(missing[:10])}{more}. "
            "ERS has balance sheets, ratios and averages per farm for the nation only."
        )
    if any(o.forecast for s in result for o in s.observations):
        warnings.append(
            f"Years after {catalogue.last_estimate} are ERS forecasts. Call them that."
        )
    if constant_dollars:
        warnings.append(
            f"In {base} dollars, with the GDP price index ERS gives in its file. "
            "UnitedStats did the division. Percentages and ratios are unchanged."
        )
    else:
        warnings.append(
            "Dollars of each year, not adjusted for inflation. Set constant_dollars "
            "to compare years far apart."
        )
    return FarmResult(
        series=result,
        released=f"{release_date(file.link.name):%Y-%m-%d}",
        citation=(
            f"{constants.AGENCY}, Farm Income and Wealth Statistics, "
            f"release of {release_date(file.link.name):%Y-%m-%d}, {FARM_PAGE}, "
            f"retrieved {file.retrieved_at:%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=provenance(
            [file],
            f"At most {MAX_SERIES} series and {MAX_OBSERVATIONS:,} values per call.",
        ),
    )


def _series(
    found: list[Row], code: str, catalogue: Catalogue, constant: bool, base: int
) -> FarmSeries:
    units = found[0].units
    deflate = constant and "dollars" in units
    if deflate:
        units = units.replace("dollars", f"{base} dollars")
        if early := [str(row.year) for row in found if row.deflator is None]:
            raise InvalidInput(
                f"ERS gives no price index for {early[-1]} to {early[0]}, so those "
                "years have no constant dollars. Start later."
            )
    return FarmSeries(
        series_id=found[0].series_id,
        title=catalogue.series[found[0].series_id].title,
        place=place_name(code),
        units=units,
        observations=[
            FarmObservation(
                year=row.year,
                value=round(row.value / row.deflator * 100, 1)
                if deflate and row.deflator
                else row.value,
                forecast=row.year > catalogue.last_estimate,
            )
            for row in sorted(found, key=lambda row: -row.year)
        ],
    )
