"""Yearly poverty and median income of every county, from Census's SAIPE program.

The Small Area Income and Poverty Estimates (SAIPE) come from a model that joins the
ACS with tax returns, SNAP records and other data, so that even the smallest county has
a figure for a single year. They are not the official poverty rate, nor the ACS rate.

Each year is one old Excel file with the nation, the states and the counties. The files
since 2005, the first year based on the ACS, have the same columns in the same order.
"""

import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import partial
from typing import NamedTuple

import xlrd
from xlrd.biffh import XLRDError
from xlrd.compdoc import CompDocError

from unitedstats.census import acs, constants, files
from unitedstats.census.schemas import (
    SmallAreaEstimate,
    SmallAreaMeasure,
    SmallAreaPlace,
    SmallAreaResult,
)
from unitedstats.core import cache
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.shared import together

FIRST_YEAR = 2005
# The newest year when this was written, 2026-12-25. The server looks for later ones.
KNOWN_YEAR = 2025
MAX_ESTIMATES = 800
SOURCE = "Small Area Income and Poverty Estimates (SAIPE)"
# Older files write "Under Age 18" for "Age 0-17" and leave out "in Families".
MINORS = r"(?:Under Age 18|Ages? 0-17)"
SCHOOL_AGE = r"Ages? 5-17(?: in Families)?"


class Measure(NamedTuple):
    column: int  # of the estimate; its interval is in the next two
    heading: str  # what the file writes over it
    label: str
    units: str


MEASURES: dict[SmallAreaMeasure, Measure] = {
    "poverty_rate": Measure(
        7, "Poverty Percent,? All Ages", "People of all ages in poverty", "Percent"
    ),
    "people_in_poverty": Measure(
        4, "Poverty Estimate,? All Ages", "People of all ages in poverty", "People"
    ),
    "child_poverty_rate": Measure(
        13, f"Poverty Percent,? {MINORS}", "People under 18 in poverty", "Percent"
    ),
    "children_in_poverty": Measure(
        10, f"Poverty Estimate,? {MINORS}", "People under 18 in poverty", "People"
    ),
    "school_age_poverty_rate": Measure(
        19,
        f"Poverty Percent,? {SCHOOL_AGE}",
        "Related children aged 5 to 17 in families in poverty",
        "Percent",
    ),
    "school_age_in_poverty": Measure(
        16,
        f"Poverty Estimate,? {SCHOOL_AGE}",
        "Related children aged 5 to 17 in families in poverty",
        "People",
    ),
    "under_5_poverty_rate": Measure(
        28, "Poverty Percent,? Ages? 0-4", "Children under 5 in poverty", "Percent"
    ),
    "under_5_in_poverty": Measure(
        25, "Poverty Estimate,? Ages? 0-4", "Children under 5 in poverty", "People"
    ),
    "median_household_income": Measure(
        22, "Median Household Income", "Median household income", "Dollars"
    ),
}
DEFAULT: list[SmallAreaMeasure] = [
    "poverty_rate",
    "people_in_poverty",
    "median_household_income",
]
BY_NAME: dict[str, SmallAreaMeasure] = {name: name for name in MEASURES}
STATES_ONLY = {"under_5_poverty_rate", "under_5_in_poverty"}
COUNTS = {name for name, about in MEASURES.items() if about.units == "People"}
LEVELS = {"010", "040", "050"}
COUNTY = "050"

NOT_THE_OFFICIAL_RATE = (
    "SAIPE poverty figures come from a model. They are not the official poverty rate, "
    "the Supplemental Poverty Measure or the ACS rate. Name SAIPE beside each figure, "
    "and do not compare it with those."
)
NOT_THE_OTHER_MEDIANS = (
    "SAIPE median income comes from a model. It is not the median of the income report "
    "or of the ACS. Name SAIPE beside each figure, and do not compare it with those."
)
CENSUS_RECOMMENDS = (
    "Census recommends SAIPE for counties. For states it recommends the ACS "
    "(census_get_acs), and for the nation the official rate and median of the yearly "
    "reports (census_get_report_table)."
)
OWN_DOLLARS = "Median income is in the dollars of each year. calc_real_values takes out inflation."


class Cell(NamedTuple):
    estimate: float
    low: float
    high: float


class Area(NamedTuple):
    geo_id: str
    name: str
    cells: dict[SmallAreaMeasure, Cell | None]


def url(year: int) -> str:
    return (
        f"{constants.SMALL_AREA_FILES}/{year}/{year}-state-and-county/"
        f"est{year % 100:02}all.xls"
    )


def parse(content: bytes) -> list[Area]:
    try:
        sheet = xlrd.open_workbook(file_contents=content).sheet_by_index(0)
    except (XLRDError, CompDocError) as exc:
        raise ValueError(f"not an Excel file: {exc}") from exc
    rows = [sheet.row_values(n) for n in range(sheet.nrows)]
    nation = next(n for n, row in enumerate(rows) if row[3] == "United States")
    _check_heading([str(cell) for cell in rows[nation - 1]])
    areas = []
    state = ""
    for row in rows[nation:]:
        # Some files end with notes, which have no postal code.
        if not str(row[2]).strip():
            continue
        code, county, name = _digits(row[0], 2), _digits(row[1], 3), str(row[3]).strip()
        if code == "00":
            geo_id = "0100000US"
        elif county == "000":
            geo_id, state = f"0400000US{code}", name
        else:
            geo_id, name = f"0500000US{code}{county}", f"{name}, {state}"
        areas.append(
            Area(geo_id, name, {m: _cell(row, a.column) for m, a in MEASURES.items()})
        )
    return areas


def _check_heading(heading: list[str]) -> None:
    """Refuse a file whose columns moved, before it gives one figure as another."""
    for about in MEASURES.values():
        found = heading[about.column : about.column + 3]
        expected = (about.heading, "90% CI Lower Bound", "90% CI Upper Bound")
        for text, pattern in zip(found, expected, strict=True):
            if not re.fullmatch(pattern, " ".join(text.split())):
                raise ValueError(f"column {text!r} where {pattern!r} was expected")


def _digits(value: object, length: int) -> str:
    # The same file writes a code as text in some rows and as a number in others.
    return str(int(float(str(value)))).zfill(length)


def _cell(row: Sequence[object], column: int) -> Cell | None:
    values = row[column : column + 3]
    # A missing figure is a period or nothing. The county of Kalawao has none.
    if any(not isinstance(value, float) for value in values):
        return None
    return Cell(*(float(str(value)) for value in values))


async def latest_year() -> int:
    key = "small-area-latest"
    known: int | None = cache.get(key)
    if known:
        return known
    # Each year comes out in December, or in January of the year after.
    newest = datetime.now(UTC).year - 1
    for year in range(newest, newest - 3, -1):
        try:
            await files.load(url(year), parse)
        except NotFound:
            continue
        cache.put(key, year, constants.CACHE_SECONDS)
        return year
    raise NotFound(f"No SAIPE file found for {newest - 2} to {newest}.")


def read_measures(measures: list[SmallAreaMeasure] | None) -> list[SmallAreaMeasure]:
    return list(dict.fromkeys(measures or DEFAULT))


def read_places(geographies: list[str]) -> acs.Selection:
    selection = acs.read_geographies(geographies)
    levels = {geo_id[:3] for geo_id in selection.geo_ids}
    levels |= {level for level, _ in selection.groups}
    if not levels <= LEVELS:
        raise InvalidInput(
            "SAIPE covers the nation, states and counties here, not cities or metro "
            "areas. census_get_acs has those."
        )
    return selection


def check_ranking(
    rank_by: SmallAreaMeasure | None,
    measures: list[SmallAreaMeasure],
    years: list[int] | None,
) -> None:
    if rank_by and years and len(set(years)) > 1:
        raise InvalidInput("Give one year to rank by.")
    if rank_by and rank_by not in measures:
        raise InvalidInput(f"Add {rank_by!r} to measures to rank by it.")


def plain(name: str) -> str:
    """A name to match by. The files write "Dona Ana", and "LaSalle" or "La Salle"."""
    text = unicodedata.normalize("NFKD", name.lower())
    return re.sub(r"[^a-z0-9,]", "", text)


def _find(selection: acs.Selection, by_year: dict[int, list[Area]]) -> dict[str, str]:
    """The places asked for, with the name each has in the newest of the years."""
    names: dict[str, str] = {}
    chosen: list[str] = []
    # A county can change its name and keep its code, so any year's name will do.
    by_name: dict[str, dict[str, None]] = {}
    for areas in by_year.values():  # newest first
        for area in areas:
            names.setdefault(area.geo_id, area.name)
            by_name.setdefault(plain(area.name), {})[area.geo_id] = None
    for level, state in selection.groups:
        chosen += [geo_id for geo_id in names if acs.in_group(geo_id, level, state)]
    for wanted in [*selection.geo_ids, *selection.names]:
        found = [wanted] if wanted in names else list(by_name.get(plain(wanted), {}))
        if not found:
            raise NotFound(_not_listed(wanted, names, by_year))
        chosen += found
    if not chosen:
        raise NotFound("SAIPE has no such group of places. It leaves out Puerto Rico.")
    return {geo_id: names[geo_id] for geo_id in dict.fromkeys(chosen)}


def _not_listed(
    wanted: str, names: dict[str, str], by_year: dict[int, list[Area]]
) -> str:
    text = f"SAIPE has no entry for {wanted!r} in {', '.join(map(str, by_year))}."
    start, _, state = plain(wanted).partition(",")
    near = [
        name
        for name in names.values()
        if start in plain(name) and plain(name).endswith(state)
    ][:8]
    if near:
        return f"{text} Close names: {'; '.join(near)}."
    if state == "connecticut":
        return f"{text} {CONNECTICUT}"
    return (
        f"{text} Write a county as 'Harris County, Texas'. Cities, metro areas and "
        "Puerto Rico are not here; census_get_acs has them."
    )


CONNECTICUT = (
    "Connecticut has its eight counties until 2021 and nine planning regions from 2022, "
    "with other borders."
)


def _observations(
    geo_id: str,
    measures: list[SmallAreaMeasure],
    by_year: dict[int, dict[str, Area]],
) -> list[SmallAreaEstimate]:
    found = []
    for year, areas in by_year.items():
        if geo_id not in areas:
            continue
        for measure in measures:
            cell = areas[geo_id].cells[measure]
            found.append(
                SmallAreaEstimate(
                    year=year,
                    measure=measure,
                    estimate=cell.estimate if cell else None,
                    low=cell.low if cell else None,
                    high=cell.high if cell else None,
                )
            )
    return found


async def get_small_areas(
    geographies: list[str],
    years: list[int] | None = None,
    measures: list[SmallAreaMeasure] | None = None,
    rank_by: SmallAreaMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> SmallAreaResult:
    selection = read_places(geographies)
    # Ranking by a measure is reason enough to show it.
    chosen = read_measures(measures or ([rank_by] if rank_by else None))
    check_ranking(rank_by, chosen, years)
    keep = rows_to_keep(rank_by, top, lowest, SmallAreaMeasure)
    early = [year for year in years or [] if year < FIRST_YEAR]
    if early:
        raise InvalidInput(too_early(early))
    newest = await latest_year()
    asked = sorted(set(years or [newest]), reverse=True)
    late = [year for year in asked if year > newest]
    if late:
        raise NotFound(
            f"SAIPE has nothing yet for {', '.join(map(str, late))}. The latest year is "
            f"{newest}."
        )
    loaded = await together([partial(files.load, url(year), parse) for year in asked])
    by_year = {y: file.value for y, file in zip(asked, loaded, strict=True)}
    names = _find(selection, by_year)
    if not rank_by and len(names) * len(asked) * len(chosen) > MAX_ESTIMATES:
        raise InvalidInput(
            f"That is more than {MAX_ESTIMATES} estimates. Ask for fewer places, years "
            "or measures, or use rank_by to get the first places only."
        )
    by_id = {y: {a.geo_id: a for a in areas} for y, areas in by_year.items()}
    places = [
        SmallAreaPlace(
            geo_id=geo_id,
            geography=name,
            estimates=_observations(geo_id, chosen, by_id),
        )
        for geo_id, name in names.items()
    ]
    total = len(places)
    if rank_by:
        places = _rank(places, rank_by, lowest)[:keep]
        if not places:
            raise NotFound(f"None of those places has a figure for {rank_by}.")
    warnings = static_warnings(asked, chosen, selection, rank_by)
    warnings += _gaps(places, asked)
    return SmallAreaResult(
        source=SOURCE,
        places=places,
        total_places=total,
        units={m: f"{MEASURES[m].units}: {MEASURES[m].label}" for m in chosen},
        warnings=warnings,
        citations=[
            f"U.S. Census Bureau, {SOURCE}, {year}, {file.url}, retrieved "
            f"{file.retrieved_at:%Y-%m-%d}."
            for year, file in zip(asked, loaded, strict=True)
        ],
        provenance=[file.provenance("census-saipe") for file in loaded],
    )


def too_early(years: list[int]) -> str:
    return (
        f"SAIPE is read here from {FIRST_YEAR} on, not {', '.join(map(str, years))}. "
        "Earlier years come from another survey, and Census advises against comparing "
        "the two."
    )


def _rank(
    places: list[SmallAreaPlace], rank_by: SmallAreaMeasure, lowest: bool
) -> list[SmallAreaPlace]:
    valued = [
        (o.estimate, place)
        for place in places
        for o in place.estimates
        if o.measure == rank_by and o.estimate is not None
    ]
    sign = 1 if lowest else -1
    valued.sort(key=lambda entry: (sign * entry[0], entry[1].geo_id))
    return [place for _, place in valued]


def static_warnings(
    years: list[int],
    measures: list[SmallAreaMeasure],
    selection: acs.Selection,
    rank_by: SmallAreaMeasure | None,
) -> list[str]:
    """What holds whatever the figures are, so that the scripts can say it too."""
    income = "median_household_income" in measures
    warnings = [NOT_THE_OTHER_MEDIANS] if income else []
    if set(measures) - {"median_household_income"}:
        warnings.insert(0, NOT_THE_OFFICIAL_RATE)
    # Counties are written "Harris County, Texas"; no other name has a comma.
    if (
        any(level != COUNTY for level, _ in selection.groups)
        or any(geo_id[:3] != COUNTY for geo_id in selection.geo_ids)
        or any("," not in name for name in selection.names)
    ):
        warnings.append(CENSUS_RECOMMENDS)
    if rank_by or selection.groups or len(selection.names) + len(selection.geo_ids) > 1:
        warnings.append(
            "Each estimate has a 90 percent confidence interval, from low to high. "
            "Where two intervals overlap, do not say that one place is above the other. "
            "SAIPE estimates of different places are correlated, and Census gives no "
            "general way to test one against another."
        )
    if len(years) > 1:
        warnings.append(
            "Estimates of different years are correlated, and calc_difference_test takes "
            "them for independent, so do not use it here. Where the intervals overlap, do not say that a figure rose or "
            "fell."
        )
        if income:
            warnings.append(OWN_DOLLARS)
        if min(years) < 2010 <= max(years) and COUNTS & set(measures):
            warnings.append(
                "Numbers of people in poverty from 2010 on rest on the 2010 census or a "
                "later one. Census asks for caution in comparing them with earlier "
                "years; the rates are comparable."
            )
        if min(years) == FIRST_YEAR:
            warnings.append(
                "2005 leaves out people in group quarters, such as dormitories and "
                "shelters, who are in the survey from 2006 on."
            )
    return warnings


def _gaps(places: list[SmallAreaPlace], years: list[int]) -> list[str]:
    warnings = []
    partial_places = [
        place.geography
        for place in places
        if {o.year for o in place.estimates} != set(years)
    ]
    if partial_places:
        more = len(partial_places) - 5
        warnings.append(
            "Not in every year, because Census changed the county or its code: "
            + "; ".join(partial_places[:5])
            + (f"; and {more} more." if more > 0 else ".")
        )
    if any(place.geo_id.startswith("0500000US09") for place in places):
        warnings.append(f"{CONNECTICUT} Do not compare the two.")
    empty = {o.measure for p in places for o in p.estimates if o.estimate is None}
    if empty & STATES_ONLY:
        warnings.append("Census publishes poverty under age 5 for states only.")
    if any(place.geo_id == "0500000US15005" for place in places):
        warnings.append("Census makes no estimates for Kalawao County, Hawaii.")
    return warnings
