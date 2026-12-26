"""American Community Survey estimates with their margins of error.

Census publishes one text file per table, year and dataset, with every place in it.
The 5-year files reach 200 MB because they go down to neighbourhoods. The nation,
regions, states and counties come first in them, so reading stops after the counties.
"""

import asyncio
import re
from datetime import UTC, datetime
from functools import partial
from itertools import pairwise
from typing import NamedTuple

from unitedstats.census import constants, files
from unitedstats.census.schemas import (
    AcsLine,
    AcsObservation,
    AcsResult,
    AcsSearchResult,
    Dataset,
)
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, NotPublic
from unitedstats.core.shared import together

MAX_OBSERVATIONS = 600
MAX_MATCHES = 20
MAX_WORDS = 40
VARIABLE = re.compile(r"([BC]\d{5}[A-I]?(?:PR)?)(?:_[EM]?(\d{3})[EM]?)?")
GEO_ID = re.compile(r"\d{3}[0-9A-Z]{4}US[0-9A-Z]*")
GROUP = re.compile(r"all (states|counties|metro areas|places)(?: in (.+))?")
LEVELS = {"states": "040", "counties": "050", "metro areas": "310", "places": "160"}
COUNTY = b"050"  # the last level read from 5-year files

# census.gov, "Notes on ACS Estimate and Annotation Values", read 2026-12-23.
CODES = {
    -666666666: "Not computed: too few sample observations, or an open-ended median.",
    -999999999: "Not shown: too few sample cases in this area.",
    -888888888: "Not applicable or not available.",
    -222222222: "No margin of error: too few sample observations.",
}
OPEN_ENDED = -333333333
CONTROLLED = -555555555
CONTROLLED_NOTE = (
    "No margin of error: the estimate is set to match an independent population or "
    "housing estimate, so it has no sampling error. Census says to treat it as zero."
)


class Line(NamedTuple):
    variable: str
    label: str
    title: str
    universe: str


class Geography(NamedTuple):
    geo_id: str
    name: str


class Selection(NamedTuple):
    """What a list of geographies asks for, before looking at Census's own list."""

    geo_ids: list[str]
    names: list[str]
    groups: list[tuple[str, str]]  # level, and state code or ""


Table = dict[str, list[str]]  # GEO_ID -> cells; the heading is under "GEO_ID"


def _address(dataset: Dataset, year: int, kind: str) -> str:
    folder = f"{constants.ACS_FILES}/{year}/table-based-SF"
    n = dataset[0]
    if kind == "geographies":
        return f"{folder}/documentation/Geos{year}{n}YR.txt"
    if kind == "lines":
        return f"{folder}/documentation/ACS{year}{n}YR_Table_Shells.txt"
    return f"{folder}/data/{n}YRData/acsdt{n}y{year}-{kind.lower()}.dat"


def parse_table(content: bytes) -> Table:
    rows = {}
    for line in content.decode("utf-8-sig").splitlines():
        cells = line.split("|")
        rows[cells[0]] = cells
    if "GEO_ID" not in rows:
        raise ValueError("no GEO_ID heading")
    return rows


def parse_geographies(content: bytes) -> list[Geography]:
    heading, *lines = content.decode("utf-8-sig").splitlines()
    at = {name: i for i, name in enumerate(heading.split("|"))}
    rows = (line.split("|") for line in lines if line)
    # Other components are parts of a place, such as its rural areas.
    return [
        Geography(r[at["GEO_ID"]], r[at["NAME"]])
        for r in rows
        if r[at["COMPONENT"]] == "00"
    ]


def parse_lines(content: bytes) -> dict[str, list[Line]]:
    heading, *rows = content.decode("utf-8-sig").splitlines()
    at = {name: i for i, name in enumerate(heading.split("|"))}
    tables: dict[str, list[Line]] = {}
    above: list[str] = []
    for row in rows:
        cells = row.split("|")
        if len(cells) < len(at):
            continue
        indent = int(float(cells[at["Indent"]]))
        label = cells[at["Label"]].strip().removesuffix("--").strip().rstrip(":")
        above = [*above[:indent], label]
        if cells[at["Unique ID"]]:
            tables.setdefault(cells[at["Table ID"]], []).append(
                Line(
                    cells[at["Unique ID"]],
                    " > ".join(above),
                    cells[at["Title"]],
                    cells[at["Universe"]],
                )
            )
    if not tables:
        raise ValueError("no table lines")
    return tables


def _past_counties(level: bytes) -> bool:
    return level.isdigit() and level > COUNTY


def _table_end(line: bytes) -> bool:
    return _past_counties(line[:3])


def _geographies_end(line: bytes) -> bool:
    cells = line.split(b"|", 3)
    return len(cells) > 2 and _past_counties(cells[2])


async def _table(dataset: Dataset, year: int, table: str) -> files.Loaded[Table]:
    end = _table_end if dataset == "5-year" else None
    return await files.load(_address(dataset, year, table), parse_table, end)


async def _geographies(dataset: Dataset, year: int) -> list[Geography]:
    end = _geographies_end if dataset == "5-year" else None
    url = _address(dataset, year, "geographies")
    return (await files.load(url, parse_geographies, end)).value


async def _lines(dataset: Dataset, year: int) -> files.Loaded[dict[str, list[Line]]]:
    return await files.load(_address(dataset, year, "lines"), parse_lines)


async def latest_year(dataset: Dataset) -> int:
    key = f"acs-latest|{dataset}"
    known: int | None = cache.get(key)
    if known:
        return known
    newest = datetime.now(UTC).year - 1
    for year in range(newest, newest - 3, -1):
        try:
            # Total population, a small table that every release has.
            await _table(dataset, year, "B01003")
        except (NotFound, NotPublic):
            continue
        cache.put(key, year, constants.CACHE_SECONDS)
        return year
    raise NotFound(f"No {dataset} ACS files found for {newest - 2} to {newest}.")


def _check_year(year: int) -> None:
    if year < constants.ACS_FIRST_YEAR:
        raise InvalidInput(
            f"ACS files are read from {constants.ACS_FIRST_YEAR} on. Census publishes "
            "earlier years in another layout that this server does not read."
        )


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _score(tables: dict[str, list[Line]], words: set[str]) -> list[tuple[int, Line]]:
    """The lines that hold any of the words, best first, with how many they hold."""
    scored = []
    for lines in tables.values():
        for line in lines:
            text = {
                _stem(w)
                for w in re.findall(
                    r"[a-z0-9]+",
                    f"{line.variable} {line.label} {line.title} {line.universe}".lower(),
                )
            }
            # "Ecuador" also finds "Ecuadorian".
            found = sum(
                w in text or (len(w) > 4 and any(t.startswith(w) for t in text))
                for w in words
            )
            if found:
                # Among equal matches, the line that says little else is the closest.
                scored.append((-found, len(text), line.variable, line))
    scored.sort()
    return [(-found, line) for found, _, _, line in scored]


async def search(query: str, dataset: Dataset, year: int | None) -> AcsSearchResult:
    words = {_stem(w) for w in re.findall(r"[a-z0-9]+", query.lower())}
    if not words:
        raise InvalidInput("Give a few words to search for.")
    if len(words) > MAX_WORDS:
        raise InvalidInput(
            f"Search for at most {MAX_WORDS} different words, such as 'median "
            "household income'."
        )
    if year is not None:
        _check_year(year)
    year = year or await latest_year(dataset)
    loaded = await _lines(dataset, year)
    # Every line of every table is read, so do it where it holds up nobody else.
    scored = await asyncio.to_thread(_score, loaded.value, words)
    return AcsSearchResult(
        dataset=dataset,
        year=year,
        matches=[AcsLine(**line._asdict()) for _, line in scored[:MAX_MATCHES]],
        total_matches=sum(found == scored[0][0] for found, _ in scored),
        provenance=loaded.provenance("census-acs-table-shells"),
    )


def read_variables(variables: list[str]) -> list[tuple[str, str | None]]:
    """Table and line of each variable; the line is None for a whole table."""
    wanted = []
    for variable in variables:
        match = VARIABLE.fullmatch(variable.strip().upper())
        if not match:
            raise InvalidInput(
                f"Not an ACS variable: {variable!r}. Write B19013_001, or B19013 for "
                "every line of the table."
            )
        wanted.append((match[1], match[2]))
    if not wanted:
        raise InvalidInput("Give at least one ACS variable.")
    return list(dict.fromkeys(wanted))


def read_geographies(geographies: list[str]) -> Selection:
    selection = Selection([], [], [])
    states = {name.lower(): code for name, code in constants.STATE_FIPS.items()}
    for geography in geographies:
        text = " ".join(geography.split())
        group = GROUP.fullmatch(text.lower())
        if group:
            state = states.get(group[2] or "", "")
            if group[2] and (not state or group[1] == "metro areas"):
                raise InvalidInput(f"Cannot list {text!r}. Name one state after 'in'.")
            selection.groups.append((LEVELS[group[1]], state))
        elif GEO_ID.fullmatch(text.upper()):
            selection.geo_ids.append(text.upper())
        elif text.lower() in {"us", "usa", "united states of america", "nation"}:
            selection.names.append("United States")
        elif text:
            selection.names.append(text)
    if not any(selection):
        raise InvalidInput("Give at least one geography.")
    # A group repeated many times would be listed as many times.
    return Selection(
        list(dict.fromkeys(selection.geo_ids)),
        list(dict.fromkeys(selection.names)),
        list(dict.fromkeys(selection.groups)),
    )


def in_group(geo_id: str, level: str, state: str) -> bool:
    return geo_id.startswith(level) and geo_id.partition("US")[2].startswith(state)


def _find(
    selection: Selection, known: list[Geography], dataset: Dataset
) -> list[Geography]:
    found = [
        g
        for level, state in selection.groups
        for g in known
        if in_group(g.geo_id, level, state)
    ]
    if selection.groups and not found:
        raise NotFound(_not_listed("that group of places", dataset))
    by_id = {g.geo_id: g for g in known}
    for geo_id in selection.geo_ids:
        if geo_id not in by_id:
            raise NotFound(_not_listed(geo_id, dataset))
        found.append(by_id[geo_id])
    for name in selection.names:
        same = [g for g in known if g.name.lower() == name.lower()]
        # A state's name wins over a smaller place that shares it.
        if len(same) > 1 and same[0].geo_id[:3] not in {"010", "040"}:
            options = ", ".join(g.geo_id for g in same)
            raise InvalidInput(f"Several places are called {name!r}: {options}")
        if not same:
            near = [g.name for g in known if name.lower() in g.name.lower()][:8]
            hint = f" Close names: {'; '.join(near)}." if near else ""
            raise NotFound(_not_listed(repr(name), dataset) + hint)
        found.append(same[0])
    return list(dict.fromkeys(found))


def _not_listed(what: str, dataset: Dataset) -> str:
    reach = (
        "1-year estimates cover areas of 65,000 people or more."
        if dataset == "1-year"
        else "From the 5-year files this server reads the nation, regions, states and "
        "counties only."
    )
    return f"The {dataset} ACS has no entry for {what}. {reach}"


def _open_ended(estimate: float) -> str:
    # Census writes "250,000+" as 250001 and "2,500-" as 2499.
    if estimate == int(estimate) and int(estimate) % 10 == 1:
        bound = f"{int(estimate) - 1:,} or more"
    elif estimate == int(estimate) and int(estimate) % 10 == 9:
        bound = f"less than {int(estimate) + 1:,}"
    else:
        bound = f"beyond the end of the scale (code {estimate:g})"
    return f"The median is {bound}. Census gives no exact figure or margin of error."


def _cells(
    row: list[str], heading: list[str], variable: str
) -> tuple[float | None, float | None, str | None]:
    table, line = variable.split("_")
    raw_estimate = row[heading.index(f"{table}_E{line}")]
    raw_margin = row[heading.index(f"{table}_M{line}")]
    if not raw_estimate:
        return None, None, "Census publishes no value here."
    estimate = float(raw_estimate)
    margin = float(raw_margin) if raw_margin else None
    if estimate in CODES:
        return None, None, CODES[int(estimate)]
    if margin == OPEN_ENDED:
        return None, None, _open_ended(estimate)
    if margin == CONTROLLED:
        return estimate, None, CONTROLLED_NOTE
    if margin in CODES:
        return estimate, None, CODES[int(margin)]
    return estimate, margin, None


def _period(dataset: Dataset, year: int) -> str:
    return str(year) if dataset == "1-year" else f"{year - 4}-{year}"


async def get_acs(
    variables: list[str],
    geographies: list[str],
    years: list[int] | None,
    dataset: Dataset,
) -> AcsResult:
    wanted = read_variables(variables)
    selection = read_geographies(geographies)
    for year in years or []:
        _check_year(year)
    asked = sorted(set(years or [await latest_year(dataset)]), reverse=True)

    documents = await together([partial(_documents, dataset, year) for year in asked])
    chosen = []  # year, table, and the lines and places to read in it
    count = 0
    for year, (shells, known) in zip(asked, documents, strict=True):
        places = _find(selection, known, dataset)
        for table, number in wanted:
            lines = [
                line
                for line in shells.get(table, [])
                if number is None or line.variable == f"{table}_{number}"
            ]
            if not lines:
                raise NotFound(
                    f"The {year} {dataset} ACS has no {table}"
                    f"{'_' + number if number else ''}. Try census_search_acs."
                )
            count += len(lines) * len(places)
            if count > MAX_OBSERVATIONS:
                raise InvalidInput(
                    f"That is more than {MAX_OBSERVATIONS} figures. Ask for fewer "
                    "variables, places or years."
                )
            chosen.append((year, table, lines, places))
    tables = await together(
        [partial(_table, dataset, year, table) for year, table, _, _ in chosen]
    )

    observations: list[AcsObservation] = []
    described: dict[str, Line] = {}
    citations, provenance, warnings = [], [], []
    for (year, table, lines, places), data in zip(chosen, tables, strict=True):
        heading = data.value["GEO_ID"]
        for line in lines:
            newer = described.setdefault(line.variable, line)
            # The dollar year in a label changes every year; the rest should not.
            if re.sub(r"\d", "", newer.label) != re.sub(r"\d", "", line.label):
                warnings.append(
                    f"{line.variable} was '{line.label}' in {year} and is "
                    f"'{newer.label}' later. Do not compare them."
                )
            for place in places:
                row = data.value.get(place.geo_id)
                estimate, margin, note = (
                    _cells(row, heading, line.variable)
                    if row
                    else (None, None, "Census does not publish this table here.")
                )
                observations.append(
                    AcsObservation(
                        variable=line.variable,
                        geography=place.name,
                        geo_id=place.geo_id,
                        period=_period(dataset, year),
                        estimate=estimate,
                        margin_of_error=margin,
                        note=note,
                    )
                )
        provenance.append(data.provenance("census-acs-summary-file"))
        n = dataset[0]
        citations.append(
            f"U.S. Census Bureau, American Community Survey {n}-Year Estimates, "
            f"{_period(dataset, year)}, Table {table}, "
            f"https://data.census.gov/table/ACSDT{n}Y{year}.{table}, "
            f"retrieved {data.retrieved_at:%Y-%m-%d}."
        )
    warnings += comparisons(asked, list(described.values()), dataset)
    warnings += connecticut(
        asked, any(o.geo_id.startswith("0500000US09") for o in observations)
    )
    return AcsResult(
        dataset=dataset,
        variables=[AcsLine(**line._asdict()) for line in described.values()],
        observations=observations,
        citations=citations,
        warnings=warnings,
        provenance=provenance,
    )


async def _documents(
    dataset: Dataset, year: int
) -> tuple[dict[str, list[Line]], list[Geography]]:
    """The lines and the places of a year's tables."""
    try:
        shells = (await _lines(dataset, year)).value
    except (NotFound, NotPublic) as exc:
        newest = await latest_year(dataset)
        raise NotFound(
            f"No {dataset} ACS estimates for {year}. The latest are for {newest}."
        ) from exc
    return shells, await _geographies(dataset, year)


CONNECTICUT = (
    "Connecticut has its eight counties until 2021 and nine planning regions from 2022, "
    "with other borders."
)


def connecticut(years: list[int], counties: bool) -> list[str]:
    """`counties`: whether counties of Connecticut are among the places."""
    if counties and min(years) <= 2021 < max(years):
        return [f"{CONNECTICUT} Do not compare one with the other."]
    return []


def comparisons(years: list[int], lines: list[Line], dataset: Dataset) -> list[str]:
    if len(years) < 2:
        return []
    warnings = [
        (
            "Before saying a figure rose or fell, run calc_difference_test with both "
            "estimates and margins of error."
        )
    ]
    if any("inflation-adjusted" in line.title.lower() for line in lines):
        warnings.append(
            "Each year's dollars are that year's own. A change between years includes "
            "inflation unless you adjust for it first."
        )
    if dataset == "5-year" and any(a - b < 5 for a, b in pairwise(years)):
        warnings.append(
            "These 5-year periods overlap and share most of their sample. Census "
            "advises comparing periods that do not overlap."
        )
    return warnings
