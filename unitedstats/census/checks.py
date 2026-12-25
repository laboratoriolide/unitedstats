"""Reads Census figures again for check_answer."""

import re
from collections.abc import Awaitable, Callable
from typing import Literal

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.census import acs, constants, indicators, population, report, trade
from unitedstats.census.questions import states
from unitedstats.census.schemas import Dataset, ReportRow, ReportTable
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


def _year_in(text: str) -> str | None:
    match = re.match(r"(?:19|20)\d\d\b", text)
    return match[0] if match else None


def _column(heading: str) -> tuple[str | None, str, bool]:
    """'2025 | Median income (dollars) | Estimate' -> year, name, is it a margin."""
    named = heading.split(" | ")
    year = next((y for part in named if (y := _year_in(part))), None)
    name = " | ".join(p for p in named if p != "Estimate" and not _year_in(p))
    margin = "margin of error" in name.lower()
    if margin:
        name = " | ".join(
            p for p in name.split(" | ") if "margin of error" not in p.lower()
        )
    # Some tables have nothing but years over their columns.
    return year, name or "Estimate", margin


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
    return f"{row.section} > {row.label}" if row.section else row.label


def _report_rows(table: ReportTable, wanted: str) -> list[tuple[str | None, ReportRow]]:
    """The rows asked for, with their year if the table has one row for each."""
    if sum(_year_in(row.label) is not None for row in table.rows) > len(table.rows) / 2:
        sections = [row.section or table.title for row in table.rows]
        section = _only("section", wanted, sections)
        return [
            (_year_in(row.label), row)
            for row in table.rows
            if (row.section or table.title) == section
        ]
    same = [r for r in table.rows if r.label.lower() == wanted.lower()]
    if len(same) != 1:
        name = _only("row", wanted, [_label(row) for row in table.rows])
        same = [r for r in table.rows if _label(r) == name][:1]
    return [(None, same[0])]


async def _report(rest: str, wanted: Wanted) -> Read:
    number, column, label = split_id(
        rest, 3, "'report/1/Median income/All households': table, column, row"
    )
    if not number.isdigit():
        raise InvalidInput(f"{number!r} is not a table number of the income report.")
    table = await report.get_report_table(int(number), None)
    if table.total_rows > len(table.rows):
        # A section by itself fits under the limit on rows.
        table = await report.get_report_table(int(number), label.split(" > ")[0])
    rows = _report_rows(table, label)
    columns = [_column(heading) for heading in table.columns]
    name = _only("column", column, [name for _, name, _ in columns])

    values: dict[str, float | None] = {}
    margins: dict[str, float | None] = {}
    for row_year, row in rows:
        for (year, heading, margin), value in zip(columns, row.values, strict=True):
            if heading == name:
                period = row_year or year or str(constants.REPORT_YEAR)
                # Census prints a year twice when it changed its method, with the new
                # one first.
                (margins if margin else values).setdefault(period, value)
    units = None
    for unit in ("Percent", "Thousands", "Dollars"):
        if unit.lower() in name.lower():
            units = unit
            break
    series = ReadSeries(
        {
            p: ReadObservation(v, margin_of_error=margins.get(p))
            for p, v in values.items()
        },
        units=units,
        place=NATION,
    )
    return series, [table.provenance]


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
    "indicator": _indicator,
}


async def _read(series_id: str, wanted: Wanted) -> Read:
    form = "one of these, a slash and the rest: " + ", ".join(KINDS)
    kind, rest = split_id(series_id, 2, form)
    if kind.lower() not in KINDS:
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {form}.")
    return await KINDS[kind.lower()](rest, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
