"""Monthly and quarterly indicators, from the file Census publishes for each program.

A series is named with Census's own codes: program, category, data type, place, and SA
or NSA for whether it is seasonally adjusted. MARTS/44X72/SM/US/SA is advance retail
sales. An adjusted series and its unadjusted version are always two series.
"""

import csv
import re
import zipfile
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime
from functools import partial
from io import BytesIO
from typing import NamedTuple

from unitedstats.census import constants, files
from unitedstats.census.files import Loaded
from unitedstats.census.indicator_schemas import (
    IndicatorInfo,
    IndicatorObservation,
    IndicatorResult,
    IndicatorSearchResult,
    IndicatorSeries,
)
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together


class Program(NamedTuple):
    title: str
    page: str
    # What Census calls the newest estimate, which it replaces in the next release.
    newest: str | None


# Titles from api.census.gov/data/timeseries/eits, read 2026-12-25.
PROGRAMS = {
    "MARTS": Program(
        "Advance Monthly Sales for Retail and Food Services",
        "https://www.census.gov/retail/sales.html",
        "advance",
    ),
    "MRTS": Program(
        "Monthly Retail Trade and Food Services",
        "https://www.census.gov/retail/index.html",
        "preliminary",
    ),
    "RESCONST": Program(
        "New Residential Construction",
        "https://www.census.gov/construction/nrc",
        "preliminary",
    ),
    "VIP": Program(
        "Construction Spending",
        "https://www.census.gov/construction/c30/c30index.html",
        "preliminary",
    ),
    "HV": Program(
        "Housing Vacancies and Homeownership",
        "https://www.census.gov/housing/hvs/index.html",
        None,
    ),
}
URL = "https://www.census.gov/econ_getzippedfile/?programCode="
# From the README inside each file.
LICENCE = (
    "Products made with these files must name the U.S. Census Bureau and the program "
    "as the source, and must not change the precision of the values."
)
FORM = "PROGRAM/CATEGORY/TYPE/PLACE/SA or NSA, such as MARTS/44X72/SM/US/SA"

UNITS = {
    "MLN$": "Millions of dollars",
    "BLN$": "Billions of dollars",
    "K": "Thousands of units",
    "PCT": "Percent",
    "RATIO": "Ratio",
}
DEFAULT_YEARS = 3
MAX_SERIES = 25
MAX_OBSERVATIONS = 1_200
MAX_MATCHES = 20

# Headline series -> everyday words their titles leave out.
HEADLINES = {
    "MARTS/44X72/SM/US/SA": "total retail sales consumer spending shopping",
    "MARTS/44X72/MPCSM/US/SA": "total retail sales growth",
    "MARTS/44Y72/SM/US/SA": "retail sales excluding without cars",
    "MARTS/44W72/SM/US/SA": "retail sales excluding without cars gasoline",
    "MARTS/454/SM/US/SA": "online internet e-commerce retail sales",
    "MARTS/722/SM/US/SA": "restaurant bar retail sales",
    "RESCONST/ASTARTS/TOTAL/US/SA": "housing starts new homes built building",
    "RESCONST/ASTARTS/SINGLE/US/SA": "housing starts new houses built building",
    "RESCONST/APERMITS/TOTAL/US/SA": "building permits new homes",
    "RESCONST/APERMITS/SINGLE/US/SA": "building permits new houses",
    "RESCONST/ACOMPLETIONS/TOTAL/US/SA": "housing completions new homes finished",
    "RESCONST/UNDERCONST/TOTAL/US/SA": "new homes being built",
    "VIP/AXXXX/T/US/SA": "construction spending value put in place",
    "VIP/XXXX/MPCT/US/SA": "construction spending growth",
    "VIP/A00XX/T/US/SA": "construction spending housing homes",
    "VIP/ANRXX/T/US/SA": "construction spending business buildings",
    "VIP/A20IX/T/US/SA": "construction spending factories plants",
    "HV/RATE/HOR/US/NSA": "homeowners own home ownership",
    "HV/RATE/SAHOR/US/SA": "homeowners own home ownership",
    "HV/RATE/RVR/US/NSA": "empty apartments renters",
    "HV/RATE/HVR/US/NSA": "empty houses for sale",
}


class Series(NamedTuple):
    title: str
    units: str
    place: str
    seasonally_adjusted: bool
    # Oldest first. None where Census withholds the figure.
    values: dict[str, float | None]
    errors: dict[str, float | None]
    # What `errors` holds, in Census's words.
    error_title: str | None

    def published(self) -> dict[str, float]:
        return {p: v for p, v in self.values.items() if v is not None}


class IndicatorFile(NamedTuple):
    series: dict[str, Series]
    updated: date


def unzip(content: bytes) -> bytes:
    with zipfile.ZipFile(BytesIO(content)) as archive:
        member = next((n for n in archive.namelist() if n.endswith("-mf.csv")), None)
        if member is None:
            raise ValueError("the zip has no CSV file")
        return archive.read(member)


def _section(lines: list[str], name: str) -> Iterator[list[str]]:
    """The rows of a section, which ends at a blank line. The heading comes first."""
    start = lines.index(name) + 1
    end = lines.index("", start) if "" in lines[start:] else len(lines)
    return csv.reader(lines[start:end])


def _by_index(lines: list[str], name: str) -> dict[str, list[str]]:
    rows = _section(lines, name)
    next(rows)
    return {row[0]: row[1:] for row in rows}


def _period(name: str) -> str:
    """'Nov-2026' -> '2026-11', 'Q3-2026' -> '2026-Q3'."""
    if quarter := re.fullmatch(r"Q([1-4])-(\d{4})", name):
        return f"{quarter[2]}-Q{quarter[1]}"
    return f"{datetime.strptime(name, '%b-%Y'):%Y-%m}"


def _number(text: str) -> float | None:
    # The files' notes: Z rounds to zero, NA is not available, (S) is withheld.
    if text.upper() in ("Z", "(Z)"):
        return 0.0
    if text in ("NA", "(NA)", "S", "(S)"):
        return None
    return float(text)


def _title(category: str, kind: str, place: str) -> str:
    # "441: Motor Vehicle and Parts Dealers"
    subject = re.sub(r"^[0-9A-Z,]+: ", "", category)
    title = kind if subject == "Rate" else f"{subject}: {kind}"
    return title if place == "United States" else f"{title}, {place}"


def parse_csv(content: bytes, program: str) -> IndicatorFile:
    lines = [line.rstrip() for line in content.decode().splitlines()]
    categories = _by_index(lines, "CATEGORIES")
    kinds = _by_index(lines, "DATA TYPES")
    # An error code is E_ and the code of the data type it belongs to.
    errors = _by_index(lines, "ERROR TYPES")
    places = _by_index(lines, "GEO LEVELS")
    periods = {
        i: _period(row[0]) for i, row in _by_index(lines, "TIME PERIODS").items()
    }
    stamp = re.search(
        r"\d\d-[A-Z][a-z]{2}-\d\d", next(_section(lines, "DATA UPDATED ON"))[1]
    )
    if stamp is None:
        raise ValueError("no update date")

    rows = _section(lines, "DATA")
    heading = next(rows)
    expected = ["per_idx", "cat_idx", "dt_idx", "et_idx", "geo_idx", "is_adj", "val"]
    if heading != expected:
        raise ValueError(f"the data columns are {heading}")
    # By category, data type, place and adjustment.
    values: dict[tuple[str, str, str, str], dict[str, float | None]] = {}
    margins: dict[tuple[str, str, str, str], dict[str, float | None]] = {}
    numbers: dict[str, float | None] = {}  # each number once, to save memory
    for period, category, kind, error, place, adjusted, text in rows:
        if text not in numbers:
            numbers[text] = _number(text)
        if error == "0":
            key = (category, kinds[kind][0], place, adjusted)
            values.setdefault(key, {})[periods[period]] = numbers[text]
        else:
            key = (category, errors[error][0].removeprefix("E_"), place, adjusted)
            margins.setdefault(key, {})[periods[period]] = numbers[text]

    kind_rows = {row[0]: row for row in kinds.values()}
    error_titles = {row[0].removeprefix("E_"): row[1] for row in errors.values()}
    found = {}
    for key, observations in values.items():
        category, code, place, adjusted = key
        category_code, subject = categories[category][:2]
        place_code, place_name = places[place]
        if place_code == "US":
            place_name = "United States"
        _, description, unit = kind_rows[code]
        units = UNITS[unit]
        if subject.startswith("Annual Rate for "):
            units += ", annual rate"
        adjustment = "SA" if adjusted == "1" else "NSA"
        name = f"{program}/{category_code}/{code}/{place_code}/{adjustment}"
        found[name] = Series(
            title=_title(subject, description, place_name),
            units=units,
            place=place_name,
            seasonally_adjusted=adjusted == "1",
            values=dict(sorted(observations.items())),
            errors=margins.get(key, {}),
            error_title=error_titles.get(code) if key in margins else None,
        )
    return IndicatorFile(found, datetime.strptime(stamp[0], "%d-%b-%y").date())


async def load(program: str) -> Loaded[IndicatorFile]:
    return await files.load(
        URL + program,
        lambda content: parse_csv(unzip(content), program),
        keep_seconds=cache.until_release(*constants.INDICATOR_RELEASES),
    )


def read_names(names: list[str]) -> list[str]:
    """The names, checked for form only. None of their characters can end a string."""
    clean = list(dict.fromkeys(name.strip().upper() for name in names))
    if not 1 <= len(clean) <= MAX_SERIES:
        raise InvalidInput(f"Give 1 to {MAX_SERIES} indicators.")
    for name in clean:
        if not re.fullmatch(r"([A-Z0-9]{1,20}/){4}N?SA", name):
            raise InvalidInput(
                f"{name!r} is not an indicator. Write it as {FORM}. "
                "census_search_indicators finds them."
            )
        program = name.split("/")[0]
        if program not in PROGRAMS:
            raise InvalidInput(
                f"There is no program {program!r}. Programs: {', '.join(PROGRAMS)}."
            )
    return clean


def read_years(start_year: int | None, end_year: int | None) -> tuple[int, int]:
    end = end_year or datetime.now(UTC).year
    start = start_year or end - DEFAULT_YEARS + 1
    if start > end:
        raise InvalidInput("start_year is after end_year.")
    return start, end


def adjusted_twin(name: str, series: Iterable[str]) -> str | None:
    """The seasonally adjusted version. Some programs give it its own category or type."""
    program, category, kind, place, adjustment = name.split("/")
    if adjustment == "SA":
        return None
    for twin in (
        f"{program}/{category}/{kind}/{place}/SA",
        f"{program}/A{category}/{kind}/{place}/SA",
        f"{program}/{category}/SA{kind}/{place}/SA",
    ):
        if twin in series:
            return twin
    return None


def newest_warning(program: str, period: str) -> str:
    warning = f"{period} is {PROGRAMS[program].newest}. Census revises it in its next "
    if program == "RESCONST":
        return f"{warning}release, and building permits some days before it."
    return f"{warning}release."


# census.gov/housing/hvs/files/qtr220/source_20q2.pdf, qtr421/source_21q4.pdf and
# qtr425/source_25q4.pdf, read 2026-12-25.
PANDEMIC = (
    "HV: visits to homes stopped on March 20, 2020 and came back in steps, and fewer "
    "households answered: 67 percent in 2020-Q2, against about 83 percent in 2019. "
    "Census could not say how much this moved the rates, so do not read the jump of "
    "homeownership in 2020-Q2, or its fall afterwards, as a change in the market."
)
SHUTDOWN = (
    "HV: 2025-Q4 covers November and December only. The survey was not taken in October "
    "2025, during the lapse in federal funding."
)


def survey_warnings(programs: Iterable[str], start: int, end: int) -> list[str]:
    """What Census says about quarters of the housing survey in these years."""
    if "HV" not in programs:
        return []
    return [
        *([PANDEMIC] if start <= 2021 and end >= 2020 else []),
        *([SHUTDOWN] if start <= 2025 <= end else []),
    ]


def _info(name: str, series: Series) -> IndicatorInfo:
    periods = list(series.published() or series.values)
    return IndicatorInfo(
        indicator=name,
        title=series.title,
        program=PROGRAMS[name.split("/")[0]].title,
        units=series.units,
        frequency="quarterly" if "Q" in periods[-1] else "monthly",
        seasonally_adjusted=series.seasonally_adjusted,
        first_period=periods[0],
        last_period=periods[-1],
    )


def _words(text: str) -> set[str]:
    # "Vacancies" finds "vacancy" and "starts" finds "start".
    found = re.findall(r"[a-z0-9]+", text.lower())
    return {re.sub(r"ies$", "y", w).removesuffix("s") for w in found}


async def search(query: str) -> IndicatorSearchResult:
    loaded = await together([partial(load, program) for program in PROGRAMS])
    every = {n: s for file in loaded for n, s in file.value.series.items()}
    words = _words(query)
    rank = {name: position for position, name in enumerate(HEADLINES)}
    ranked = []
    for name, series in every.items():
        program, _, _, place, _ = name.split("/")
        text = f"{name} {series.title} {PROGRAMS[program].title} "
        score = len(words & _words(text + HEADLINES.get(name, "")))
        if score:
            order = (
                -score,
                rank.get(name, len(rank)),
                not series.seasonally_adjusted,
                place != "US",
                series.units == "Percent",
                program == "MRTS",
                len(series.title),
            )
            ranked.append((order, name))
    ranked.sort()
    names = [n for _, n in ranked[:MAX_MATCHES]]
    if not words:
        names = [n for n in HEADLINES if n in every]
    return IndicatorSearchResult(
        matches=[_info(name, every[name]) for name in names],
        note=(
            f"At most {MAX_MATCHES} matches, seasonally adjusted and national first. "
            "SA at the end means adjusted, NSA not. MARTS has the newest month of "
            "retail sales; MRTS comes a month later, with more kinds of store and "
            "inventories. An empty query lists the headlines."
        ),
        provenance=provenance(loaded),
    )


def provenance(loaded: list[Loaded[IndicatorFile]]) -> Provenance:
    return Provenance(
        source="census-economic-indicators",
        url=" ".join(file.url for file in loaded),
        queried_at=min(file.retrieved_at for file in loaded),
        cached=all(file.cached for file in loaded),
        limits=(
            f"At most {MAX_SERIES} indicators and {MAX_OBSERVATIONS:,} values per call."
        ),
        licence=LICENCE,
        notice=constants.NOTICE,
    )


async def get_indicators(
    names: list[str], start_year: int | None = None, end_year: int | None = None
) -> IndicatorResult:
    names = read_names(names)
    start, end = read_years(start_year, end_year)
    programs = list(dict.fromkeys(name.split("/")[0] for name in names))
    downloads = await together([partial(load, program) for program in programs])
    loaded = dict(zip(programs, downloads, strict=True))

    result, warnings = [], []
    for name in names:
        code = name.split("/")[0]
        file, about = loaded[code], PROGRAMS[code]
        series = file.value.series.get(name)
        if series is None:
            warnings.append(f"{name} is not in Census's {code} file.")
            continue
        info = _info(name, series)
        asked = {p: v for p, v in series.values.items() if start <= int(p[:4]) <= end}
        observations = [
            IndicatorObservation(
                period=period, value=value, sampling_error=series.errors.get(period)
            )
            for period, value in reversed(asked.items())
            if value is not None
        ]
        if not observations:
            warnings.append(
                f"{name} has no value from {start} to {end}. It runs from "
                f"{info.first_period} to {info.last_period}."
            )
            continue
        if gaps := len(asked) - len(observations):
            warnings.append(
                f"Census withholds {name} for {gaps} of the {len(asked)} periods asked "
                "for; they are left out."
            )
        if about.newest and observations[0].period == max(series.values):
            warnings.append(f"{name}: {newest_warning(code, observations[0].period)}")
        adjusted = "" if series.seasonally_adjusted else "not "
        result.append(
            IndicatorSeries(
                **info.model_dump(),
                sampling_error_is=series.error_title,
                observations=observations,
                citation=(
                    f"U.S. Census Bureau, {about.title}, {series.title}, {adjusted}"
                    f"seasonally adjusted, series {name}, updated "
                    f"{file.value.updated:%Y-%m-%d}, {about.page}, retrieved "
                    f"{file.retrieved_at:%Y-%m-%d}."
                ),
            )
        )
    if not result:
        raise NotFound(" ".join(warnings) + " Find it with census_search_indicators.")
    warnings += survey_warnings({s.indicator[:2] for s in result}, start, end)
    total = sum(len(s.observations) for s in result)
    if total > MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is {total:,} values, and the limit is {MAX_OBSERVATIONS:,}. Ask for "
            "fewer years or indicators."
        )
    return IndicatorResult(
        series=result, warnings=warnings, provenance=provenance([*loaded.values()])
    )
