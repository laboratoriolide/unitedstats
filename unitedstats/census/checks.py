"""Reads Census figures again for check_answer."""

import re
from collections.abc import Awaitable, Callable
from typing import Literal

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.census import (
    acs,
    constants,
    county_business,
    indicators,
    population,
    report,
    small_area,
    trade,
)
from unitedstats.census.questions import states
from unitedstats.census.schemas import Dataset, Report, ReportRow
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance

Read = tuple[ReadSeries, list[Provenance]]
NATION = "United States"
FLOWS = ("exports", "imports", "balance")
FIRST_TRADE_YEAR = 1985


async def _trade(rest: str, wanted: Wanted) -> Read:
    flow, partner = split_id(rest, 2, "'trade/balance/Ecuador'")
    if flow.lower() not in FLOWS:
        raise InvalidInput(f"Trade has {', '.join(FLOWS)}, not {flow!r}.")
    observations: dict[str, ReadObservation] = {}
    frequencies: tuple[Literal["annual", "monthly"], ...] = ("annual", "monthly")
    for frequency in frequencies:
        result = await trade.get_trade([partner], FIRST_TRADE_YEAR, None, frequency)
        found = result.partners[0]
        observations |= {
            o.period: ReadObservation(getattr(o, flow.lower()), partial=o.months)
            for o in found.observations
        }
    series = ReadSeries(
        observations,
        units=result.units,
        seasonally_adjusted=found.code == trade.WORLD_ADJUSTED,
        # A question about the country of Georgia does not name the state.
        place=None if states(found.name) else NATION,
        partners=(found.name, partner),
    )
    return series, [result.provenance]


async def _acs(rest: str, wanted: Wanted, dataset: Dataset) -> Read:
    n = dataset[0]
    variable, place = split_id(rest, 2, f"'acs{n}/B19013_001/Texas'")
    if acs.read_variables([variable])[0][1] is None:
        raise InvalidInput(f"Give the line of {variable} too, such as {variable}_001.")
    # The newest year first: it shows whether the variable and the place exist.
    results = [await acs.get_acs([variable], [place], None, dataset)]
    if len(results[0].observations) != 1:
        raise InvalidInput(f"Name one place, not {place!r}.")
    years = set()
    for period in wanted.periods:
        year = parts(period).year
        years |= {year, year - 1} if wanted.changes and n == "1" else {year}
    newest = parts(results[0].observations[0].period).year
    for year in sorted(years):
        if constants.ACS_FIRST_YEAR <= year < newest:
            try:
                results.append(await acs.get_acs([variable], [place], [year], dataset))
            except NotFound:
                continue
    title = results[0].variables[0].title.lower()
    series = ReadSeries(
        {
            o.period: ReadObservation(
                o.estimate,
                footnotes=(o.note,) if o.note else (),
                margin_of_error=o.margin_of_error,
            )
            for result in results
            for o in result.observations
        },
        units="Dollars" if "dollars" in title else None,
        place=results[0].observations[0].geography,
        separate_samples=n == "1",
    )
    return series, [p for result in results for p in result.provenance]


async def _population(rest: str, wanted: Wanted) -> Read:
    field, place = split_id(rest, 2, "'population/births/Texas'")
    field = field.lower()
    allowed = [*population.COLUMNS, "percent_change"]
    if field not in allowed:
        raise InvalidInput(f"Population has {', '.join(allowed)}, not {field!r}.")

    async def get(years: list[int] | None, vintage: int | None):
        return await population.get_population(
            [place], years, None, None, False, 0, vintage
        )

    newest = await get(None, None)
    if len(newest.places) != 1:
        raise InvalidInput(f"Name one place, not {place!r}.")
    years = {newest.vintage}
    for period in wanted.periods:
        year = parts(period).year
        years |= {year, year - 1} if wanted.changes else {year}
    covered = [y for y in years if population.FIRST_YEAR <= y <= newest.vintage]
    result = await get(covered, newest.vintage)
    found = result.places[0]
    series = ReadSeries(
        {
            str(o.year): ReadObservation(
                getattr(o, field),
                partial="April to June"
                if o.year == population.FIRST_YEAR and field != "population"
                else None,
            )
            for o in found.observations
        },
        units="Percent" if field == "percent_change" else "People",
        place=found.geography,
    )
    return series, result.provenance


async def _small_area(rest: str, wanted: Wanted) -> Read:
    name, place = split_id(rest, 2, "'saipe/poverty_rate/Harris County, Texas'")
    measure = small_area.BY_NAME[pick(name, small_area.BY_NAME, "SAIPE measure")]
    newest = await small_area.latest_year()
    years = {newest}
    for period in wanted.periods:
        year = parts(period).year
        years |= {year, year - 1} if wanted.changes else {year}
    covered = [y for y in years if small_area.FIRST_YEAR <= y <= newest]
    result = await small_area.get_small_areas([place], covered, [measure])
    if len(result.places) != 1:
        raise InvalidInput(f"Name one place, not {place!r}.")
    found = result.places[0]
    note = (
        small_area.NOT_THE_OTHER_MEDIANS
        if measure == "median_household_income"
        else small_area.NOT_THE_OFFICIAL_RATE
    )
    series = ReadSeries(
        {
            str(o.year): ReadObservation(
                o.estimate,
                margin_of_error=round(o.high - o.estimate, 1)
                if o.high is not None and o.estimate is not None
                else None,
            )
            for o in found.estimates
        },
        units=small_area.MEASURES[measure].units,
        place=found.geography,
        note=note,
    )
    return series, result.provenance


async def _county_business(rest: str, wanted: Wanted) -> Read:
    industry_name, name, place = split_id(
        rest, 3, "'cbp/all/pay_per_job/Harris County, Texas'"
    )
    measure = county_business.MEASURES[
        pick(name, county_business.MEASURES, "CBP measure")
    ]
    industry = county_business.INDUSTRY_NAMES[
        pick(industry_name, county_business.INDUSTRY_NAMES, "CBP industry")
    ]
    newest = await county_business.latest_year()
    years = {newest}
    for period in wanted.periods:
        year = parts(period).year
        years |= {year, year - 1} if wanted.changes else {year}
    observations: dict[str, ReadObservation] = {}
    sources = []
    county = place
    for year in sorted(years):
        if not county_business.FIRST_YEAR <= year <= newest:
            continue
        result = await county_business.get_county_business([place], year, industry)
        if len(result.places) != 1:
            raise InvalidInput(f"Name one county, not {place!r}.")
        found = result.places[0]
        county = found.geography
        observations[str(year)] = ReadObservation(getattr(found, measure))
        sources.append(result.provenance)
    units = {
        "jobs": "Jobs",
        "annual_payroll": "Thousands of dollars",
        "pay_per_job": "Dollars",
        "establishments": "Establishments",
    }
    note = county_business.PAY if measure == "pay_per_job" else county_business.COVERAGE
    series = ReadSeries(observations, units=units[measure], place=county, note=note)
    return series, sources


def _year_in(text: str) -> str | None:
    match = re.match(r"(?:19|20)\d\d\b", text)
    return match[0] if match else None


def _column(heading: str) -> tuple[str | None, str, bool]:
    """'2025 | Median income (dollars) | Estimate' -> year, name, is it a margin."""
    named = heading.split(" | ")
    year = next((y for part in named if (y := _year_in(part))), None)
    kept = []
    for part in named:
        # "SPM 2025" is a measure and a year.
        measured = re.fullmatch(r"(SPM|Official\+?) ((?:19|20)\d\d)", part)
        if measured:
            year = measured[2]
            kept.append(measured[1])
        elif part != "Estimate" and not _year_in(part):
            kept.append(part)
    margin = any("margin of error" in p.lower() for p in named)
    name = " | ".join(p for p in kept if "margin of error" not in p.lower())
    # Some tables have nothing but years over their columns.
    return year, name or "Estimate", margin


def _columns(headings: list[str]) -> list[tuple[str | None, str, bool]]:
    """The columns by year and name. A margin has the name of the figure before it."""
    columns: list[tuple[str | None, str, bool]] = []
    for heading in headings:
        year, name, margin = _column(heading)
        if margin and columns:
            year, name, _ = columns[-1]
        columns.append((year, name, margin))
    return columns


def _only(what: str, wanted: str, names: list[str]) -> str:
    """The one name that is, or else starts with, or else contains, the text."""
    unique = list(dict.fromkeys(names))
    text = wanted.lower()
    found = [n for n in unique if n.lower() == text]
    found = found or [n for n in unique if n.lower().startswith(text)]
    found = found or [n for n in unique if text in n.lower()]
    if len(found) != 1:
        options = "; ".join((found or unique)[:20])
        raise InvalidInput(f"Name one {what}, not {wanted!r}. Options: {options}.")
    return found[0]


def _label(row: ReportRow) -> str:
    """Section and label, without the year that some sections start with."""
    parts = [p for p in (row.section or "").split(" > ") if p and not _year_in(p)]
    return " > ".join([*parts, row.label])


def _report_rows(
    table: report.Parsed, wanted: str
) -> list[tuple[str | None, ReportRow]]:
    """The rows asked for, with their year if the table has one row for each."""
    if sum(_year_in(row.label) is not None for row in table.rows) > len(table.rows) / 2:
        sections = [row.section or table.title for row in table.rows]
        section = _only("section", wanted, sections)
        found = [
            (_year_in(row.label), row)
            for row in table.rows
            if (row.section or table.title) == section
        ]
        # Census prints a year twice when it changed its method, with the new one
        # nearer to today.
        return found if (found[0][0] or "") >= (found[-1][0] or "") else found[::-1]
    names = [_label(row) for row in table.rows]
    same = {_label(r) for r in table.rows if r.label.lower() == wanted.lower()}
    name = same.pop() if len(same) == 1 else _only("row", wanted, names)
    by_year: dict[str | None, ReportRow] = {}
    for row in table.rows:
        if _label(row) == name:
            year = _year_in(row.section or "")
            if year in by_year:
                raise InvalidInput(
                    f"The table has several rows called {name!r}. Cite another row."
                )
            by_year[year] = row
    return list(by_year.items())


def _report_units(name: str, section: str | None, basis: str) -> str | None:
    """The unit of a column: in its heading, over its rows, or under the title."""
    text = f"{name} {section or ''}".lower()
    basis = basis.lower()
    # Not "percentile": incomes at a percentile are in dollars.
    if re.search(r"\bpercent(age)?\b", text) or "rate" in name.lower().split(" | "):
        return "Percent"
    if "thousands" in text:
        return "Thousands"
    if "dollars" in text or re.match(r"in (nominal )?dollars", basis):
        return "Dollars"
    if re.search(r"\b(number|total)\b", text) and re.search(
        r"\b(numbers|population|people)\b[^.]* in thousands", basis
    ):
        return "Thousands"
    if "percentage points" in basis and "thousands" not in basis:
        return "Percent"
    return None


async def _report(rest: str, wanted: Wanted, kind: Report = "income") -> Read:
    example = {
        "income": "report/1/Median income/All households",
        "poverty": "poverty/1/Below poverty | Percent/Total",
        "health_insurance": "health-insurance/6/All persons/All Persons",
    }[kind]
    number, column, label = split_id(rest, 3, f"{example!r}: table, column, row")
    if not number.isdigit():
        raise InvalidInput(f"{number!r} is not a table number of the report.")
    loaded = await report.read_table(kind, int(number))
    table = loaded.value
    rows = _report_rows(table, label)
    columns = _columns(table.columns)
    name = _only("column", column, [name for _, name, margin in columns if not margin])

    # The tables of the states average three years.
    average = re.search(r"3-year average", f"{table.title} {table.basis}".lower())
    last = str(constants.REPORT_YEAR)
    whole = f"{constants.REPORT_YEAR - 2}-{last}" if average else last
    values: dict[str, float | None] = {}
    margins: dict[str, float | None] = {}
    for row_year, row in rows:
        for (year, heading, margin), value in zip(columns, row.values, strict=True):
            if heading == name:
                period = row_year or year or whole
                (margins if margin else values).setdefault(period, value)
    first = rows[0][1]
    place = first.label if first.label in constants.STATE_FIPS else NATION
    series = ReadSeries(
        {
            p: ReadObservation(v, margin_of_error=margins.get(p))
            for p, v in values.items()
        },
        units=_report_units(name, first.section, table.basis),
        place=place,
        note=report.measure(kind, int(number), f"{name} {_label(first)}"),
    )
    return series, [loaded.provenance(report.published(kind).source)]


async def _indicator(rest: str, wanted: Wanted) -> Read:
    [name] = indicators.read_names([rest])
    program = name.split("/")[0]
    loaded = await indicators.load(program)
    found = loaded.value.series.get(name)
    if found is None:
        raise NotFound(
            f"{name} is not in Census's {program} file. Find it with "
            "census_search_indicators."
        )
    # Only the homeownership file has margins; the others have standard errors.
    has_margin = "Confidence Interval" in (found.error_title or "")
    newest = max(found.values) if indicators.PROGRAMS[program].newest else None
    series = ReadSeries(
        {
            p: ReadObservation(
                v,
                preliminary=p == newest,
                margin_of_error=found.errors.get(p) if has_margin else None,
            )
            for p, v in found.values.items()
        },
        units=found.units,
        seasonally_adjusted=found.seasonally_adjusted,
        adjusted_twin=indicators.adjusted_twin(name, loaded.value.series),
        place=found.place,
    )
    return series, [indicators.provenance([loaded])]


KINDS: dict[str, Callable[[str, Wanted], Awaitable[Read]]] = {
    "acs1": lambda rest, wanted: _acs(rest, wanted, "1-year"),
    "acs5": lambda rest, wanted: _acs(rest, wanted, "5-year"),
    "trade": _trade,
    "population": _population,
    "report": _report,
    "poverty": lambda rest, wanted: _report(rest, wanted, "poverty"),
    "health-insurance": lambda rest, wanted: _report(rest, wanted, "health_insurance"),
    "indicator": _indicator,
    "saipe": _small_area,
    "cbp": _county_business,
}


async def _read(series_id: str, wanted: Wanted) -> Read:
    form = "one of these, a slash and the rest: " + ", ".join(KINDS)
    kind, rest = split_id(series_id, 2, form)
    if kind.lower() not in KINDS:
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {form}.")
    return await KINDS[kind.lower()](rest, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
