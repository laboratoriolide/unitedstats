"""Jobs, payroll and pay in every county, from Census's County Business Patterns (CBP).

Each year is one zipped text file with a row for every county and industry. It is the
only file read here that has the jobs of all counties at once, so it can rank them.
"""

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from io import BytesIO
from typing import NamedTuple
from zipfile import ZipFile

from unitedstats.bls.counties import COUNTIES
from unitedstats.census import acs, constants, files
from unitedstats.census.acs import CONNECTICUT
from unitedstats.census.schemas import (
    BusinessIndustry,
    BusinessMeasure,
    BusinessPlace,
    BusinessResult,
)
from unitedstats.census.small_area import COUNTY, plain
from unitedstats.core import cache
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput, NotFound

SOURCE = "County Business Patterns (CBP)"
# The first year in which Census gives every figure it publishes as a number.
FIRST_YEAR = 2018
# The newest year when this was written, 2026-12-25. The server looks for later ones.
KNOWN_YEAR = 2023
MAX_PLACES = 300
# Below these many jobs a few employers decide the average, so a ranking by pay leaves
# the county out unless the caller asks for it.
MIN_JOBS, MIN_JOBS_OF_ONE_INDUSTRY = 10_000, 1_000

# Industry -> its code in the file, which has two digits even where NAICS joins several.
INDUSTRIES: dict[BusinessIndustry, str] = {
    "all": "------",
    "agriculture support and forestry": "11----",
    "mining, oil and gas": "21----",
    "utilities": "22----",
    "construction": "23----",
    "manufacturing": "31----",
    "wholesale trade": "42----",
    "retail trade": "44----",
    "transportation and warehousing": "48----",
    "information": "51----",
    "finance and insurance": "52----",
    "real estate": "53----",
    "professional, scientific and technical services": "54----",
    "management of companies": "55----",
    "administrative and waste services": "56----",
    "private education": "61----",
    "health care and social assistance": "62----",
    "arts, entertainment and recreation": "71----",
    "accommodation and food services": "72----",
    "other services": "81----",
}
INDUSTRY_NAMES: dict[str, BusinessIndustry] = {name: name for name in INDUSTRIES}
UNITS: dict[BusinessMeasure, str] = {
    "jobs": "Paid employees in mid-March, full-time and part-time",
    "annual_payroll": "Thousands of dollars in the year, before deductions",
    "pay_per_job": "Dollars: annual_payroll divided by jobs, computed by this server",
    "establishments": "Workplaces with paid employees",
}
MEASURES: dict[str, BusinessMeasure] = {name: name for name in UNITS}
COLUMNS = ("fipstate", "fipscty", "naics", "emp_nf", "emp", "ap_nf", "ap", "est")
# Not a county: employers with no fixed place in the state, or whose county is unknown.
STATEWIDE = "999"

COVERAGE = (
    "CBP counts jobs by where the workplace is, not where people live. It leaves out "
    "most government employees, the self-employed, railroads, farms and private "
    "households, so do not call its jobs total employment, nor compare them with those "
    "of BLS."
)
PAY = (
    "pay_per_job is not a wage: it divides the payroll of the year by the jobs of "
    "mid-March, full-time and part-time together. Seasonal or part-time work, bonuses "
    "and headquarters move it."
)
NOISE = (
    "Census changes each figure a little to protect employers: G is under 2 percent, H "
    "from 2 to under 5, and J is 5 or more. Do not rank counties whose figures differ by "
    "less than that."
)
OLDER = "CBP comes out late. For one county by name, bls_get_series has newer jobs and wages."
UNLISTED = (
    "Census leaves out an industry of a county with fewer than three establishments."
)


class Row(NamedTuple):
    jobs: int | None
    jobs_noise: str
    payroll: int | None
    payroll_noise: str
    establishments: int


Business = dict[str, dict[str, Row]]  # industry code -> county code -> figures


def _names() -> dict[str, str]:
    states = {code: name for name, code in constants.STATE_FIPS.items()}
    names = {
        code: f"{name}, {states[code[:2]]}"
        for code, name in COUNTIES.items()
        if code[:2] in states
    }
    return names | {
        "11001": "District of Columbia, District of Columbia",
        "15005": "Kalawao County, Hawaii",
        # Two census areas since 2019, which the list of 2020 has.
        "02261": "Valdez-Cordova Census Area, Alaska",
    }


NAMES = _names()
BY_NAME = {plain(name): code for code, name in NAMES.items()}


# The words of a question for each industry, in this order.
INDUSTRY_WORDS: tuple[tuple[str, BusinessIndustry], ...] = (
    (r"manufactur\w*|factor(?:y|ies)", "manufacturing"),
    (r"construction|building trades?", "construction"),
    (r"health ?care|hospitals?|social assistance", "health care and social assistance"),
    (r"retail|stores?|shops?", "retail trade"),
    (r"wholesale", "wholesale trade"),
    (
        r"warehous\w+|transportation|trucking|logistics",
        "transportation and warehousing",
    ),
    (
        r"restaurants?|hotels?|food services?|hospitality",
        "accommodation and food services",
    ),
    (r"financ\w+|insurance|banking", "finance and insurance"),
    (r"real estate", "real estate"),
    (r"mining|oil|gas|drilling", "mining, oil and gas"),
    (r"utilities", "utilities"),
    (r"software|media|publishing|information (?:sector|industry)", "information"),
    (
        r"professional services|scientific|engineering|consulting|legal services",
        "professional, scientific and technical services",
    ),
    (r"arts|entertainment|recreation", "arts, entertainment and recreation"),
    (r"private (?:schools?|education|universities)", "private education"),
)


def industry_in(text: str) -> BusinessIndustry:
    """The broad industry that a question in lowercase names, or all of them."""
    for words, industry in INDUSTRY_WORDS:
        if re.search(rf"\b(?:{words})\b", text):
            return industry
    return "all"


def url(year: int) -> str:
    return f"{constants.COUNTY_BUSINESS_FILES}/{year}/cbp{year % 100:02}co.zip"


def parse(content: bytes) -> Business:
    """The totals and broad industries. The file has a million more detailed rows."""
    found: Business = {code: {} for code in INDUSTRIES.values()}
    with ZipFile(BytesIO(content)) as folder:
        [name] = folder.namelist()
        with folder.open(name) as lines:
            heading = _cells(next(lines))
            at = [heading.index(column) for column in COLUMNS]
            if at[2] != 2:
                raise ValueError("naics is not the third column")
            for line in lines:
                if not line.split(b",", 3)[2].endswith(b'----"'):
                    continue
                cells = _cells(line)
                state, county, code, *figures = (cells[i] for i in at)
                if code in found and county != STATEWIDE:
                    found[code][state + county] = _row(*figures)
    if not found["------"]:
        raise ValueError("no totals")
    return found


def _cells(line: bytes) -> list[str]:
    return [cell.strip('"') for cell in line.decode("latin-1").strip().split(",")]


def _row(noise: str, jobs: str, pay_noise: str, payroll: str, places: str) -> Row:
    # D and S mark a figure that Census withholds, and writes as zero.
    return Row(
        None if noise in "DSN" else int(jobs),
        noise,
        None if pay_noise in "DSN" else int(payroll),
        pay_noise,
        int(places),
    )


async def latest_year() -> int:
    key = "county-business-latest"
    known: int | None = cache.get(key)
    if known:
        return known
    newest = datetime.now(UTC).year - 1
    for year in range(newest, KNOWN_YEAR - 1, -1):
        try:
            await files.load(url(year), parse)
        except NotFound:
            continue
        cache.put(key, year, constants.CACHE_SECONDS)
        return year
    raise NotFound(f"No CBP file found for {KNOWN_YEAR} to {newest}.")


def read_places(geographies: list[str] | None) -> acs.Selection:
    selection = acs.read_geographies(geographies or ["all counties"])
    levels = {geo_id[:3] for geo_id in selection.geo_ids}
    levels |= {level for level, _ in selection.groups}
    nation_or_state = {"United States", *constants.STATE_FIPS} - {
        "District of Columbia"
    }
    if levels - {COUNTY} or nation_or_state & set(selection.names):
        raise InvalidInput(
            "This tool has counties only: 'Harris County, Texas', 'all counties' or "
            "'all counties in Texas'. For a state or the nation use bls_get_series."
        )
    return selection


def fewest_jobs(
    rank_by: BusinessMeasure | None, industry: BusinessIndustry, asked: int | None
) -> int:
    """The jobs a county needs to be ranked."""
    if asked is not None:
        if rank_by is None:
            raise InvalidInput("min_jobs needs rank_by.")
        if asked < 0:
            raise InvalidInput("min_jobs must be 0 or more.")
        return asked
    if rank_by != "pay_per_job":
        return 0
    return MIN_JOBS if industry == "all" else MIN_JOBS_OF_ONE_INDUSTRY


def check_year(year: int) -> None:
    if year < FIRST_YEAR:
        raise InvalidInput(f"CBP is read here from {FIRST_YEAR} on, not {year}.")


def code_of(wanted: str) -> str:
    """The code of a name or GEO_ID, or "" if no county is called that."""
    if wanted.startswith("0500000US"):
        return wanted.removeprefix("0500000US")
    if wanted == "District of Columbia":
        return "11001"
    return BY_NAME.get(plain(wanted), "")


def _find(selection: acs.Selection, listed: Iterable[str]) -> list[str]:
    """The codes asked for. `listed` are those of the year's file."""
    codes = list(listed)
    chosen = [
        code
        for _, state in selection.groups
        for code in codes
        if code.startswith(state)
    ]
    for wanted in [*selection.geo_ids, *selection.names]:
        code = code_of(wanted)
        if code not in codes:
            raise NotFound(_not_listed(wanted))
        chosen.append(code)
    if not chosen:
        raise NotFound("CBP has no counties there. This file leaves out Puerto Rico.")
    return list(dict.fromkeys(chosen))


def _not_listed(wanted: str) -> str:
    text = f"CBP has no county called {wanted!r} in that year."
    start, _, state = plain(wanted).partition(",")
    if state == "connecticut":
        return f"{text} {CONNECTICUT}"
    near = [
        NAMES[code]
        for name, code in BY_NAME.items()
        if start in name and name.endswith(state)
    ][:8]
    if near:
        return f"{text} Close names: {'; '.join(near)}."
    return f"{text} Write it as 'Harris County, Texas'."


def _place(code: str, row: Row | None) -> BusinessPlace:
    name = NAMES.get(code, f"County {code}")
    if row is None:
        return BusinessPlace(geo_id=f"0500000US{code}", geography=name)
    pay = round(row.payroll * 1000 / row.jobs) if row.jobs and row.payroll else None
    return BusinessPlace(
        geo_id=f"0500000US{code}",
        geography=name,
        jobs=row.jobs,
        annual_payroll=row.payroll,
        pay_per_job=pay,
        establishments=row.establishments,
        jobs_noise=row.jobs_noise,
        payroll_noise=row.payroll_noise,
    )


async def get_county_business(
    geographies: list[str] | None = None,
    year: int | None = None,
    industry: BusinessIndustry = "all",
    rank_by: BusinessMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
    min_jobs: int | None = None,
) -> BusinessResult:
    selection = read_places(geographies)
    keep = rows_to_keep(rank_by, top, lowest, BusinessMeasure)
    needed = fewest_jobs(rank_by, industry, min_jobs)
    if year is not None:
        check_year(year)
    newest = await latest_year()
    chosen = year or newest
    if chosen > newest:
        raise NotFound(
            f"CBP has nothing yet for {chosen}. The latest year is {newest}."
        )
    loaded = await files.load(url(chosen), parse)
    rows = loaded.value[INDUSTRIES[industry]]
    codes = _find(selection, loaded.value["------"])
    if not rank_by and len(codes) > MAX_PLACES:
        raise InvalidInput(
            f"That is {len(codes):,} counties, and the limit is {MAX_PLACES}. Ask for "
            "one state, or use rank_by to get the first places only."
        )
    places = [_place(code, rows.get(code)) for code in codes]
    total = len(places)
    warnings = static_warnings(chosen, industry, rank_by)
    if rank_by:
        valued = [p for p in places if getattr(p, rank_by) is not None]
        large = [p for p in valued if (p.jobs or 0) >= needed]
        if not large:
            raise NotFound(
                f"None of those {total:,} counties has {needed:,} jobs and a figure for "
                f"{rank_by}. Set a lower min_jobs."
            )
        if needed:
            warnings.append(
                f"Ranked: {len(large):,} counties with {needed:,} jobs or more. Left "
                f"out: {len(valued) - len(large):,} smaller ones, where a few employers "
                "decide the average. Say so. min_jobs=0 puts them in."
            )
        places = _rank(large, rank_by, lowest)[:keep]
    empty = [p.geography for p in places if p.establishments is None]
    if empty:
        more = f"; and {len(empty) - 5} more" if len(empty) > 5 else ""
        warnings.append(f"{UNLISTED} So it is with {'; '.join(empty[:5])}{more}.")
    return BusinessResult(
        source=SOURCE,
        year=chosen,
        industry=industry,
        units=UNITS,
        places=places,
        total_places=total,
        warnings=warnings,
        citation=(
            f"U.S. Census Bureau, {SOURCE}, {chosen}, {loaded.url}, retrieved "
            f"{loaded.retrieved_at:%Y-%m-%d}."
        ),
        provenance=loaded.provenance("census-cbp"),
    )


def _rank(
    places: list[BusinessPlace], rank_by: BusinessMeasure, lowest: bool
) -> list[BusinessPlace]:
    sign = 1 if lowest else -1
    return sorted(places, key=lambda p: (sign * getattr(p, rank_by), p.geo_id))


def static_warnings(
    year: int, industry: BusinessIndustry, rank_by: BusinessMeasure | None
) -> list[str]:
    """What holds whatever the figures are, so that the scripts can say it too."""
    warnings = [COVERAGE, PAY, NOISE]
    if rank_by:
        warnings.append(
            "Employers with no fixed place in a state, or whose county is unknown, are "
            "in no county, so they are not ranked."
        )
        if industry != "all":
            warnings.append(UNLISTED)
    else:
        warnings.append(OLDER)
    return warnings
