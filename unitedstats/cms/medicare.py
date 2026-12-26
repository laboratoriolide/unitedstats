"""People enrolled in Medicare: the nation, states and counties, by month or year."""

import re
from typing import Literal, get_args

from unitedstats.cms import constants
from unitedstats.cms.client import (
    MONTHS,
    Filter,
    MedicareCount,
    Reply,
    fetch_medicare,
)
from unitedstats.cms.constants import NATION
from unitedstats.cms.places import (
    STATES,
    Frequency,
    Selection,
    check_dates,
    choose,
    plain,
    read_places,
)
from unitedstats.cms.schemas import MedicareResult, MedicareRow
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance

Measure = Literal[
    "beneficiaries",
    "original_medicare",
    "medicare_advantage",
    "medicare_advantage_percent",
    "aged",
    "disabled",
    "part_d",
    "dual_eligible",
]
FIRST_YEAR = 2013
UNKNOWN = "Unknown"

YEARLY = (
    "A yearly figure is the average over the year: the months that each person was "
    "enrolled, divided by 12. It is not everyone enrolled at some time in the year, and "
    "it is not comparable with the figure of one month."
)
KINDS = (
    "original_medicare and medicare_advantage add up to beneficiaries, and so do aged "
    "and disabled, except for rounding in a year. medicare_advantage includes other "
    "private health plans, as CMS counts them."
)
NEVER_ADD = (
    "People in both programs (dual_eligible) are in Medicare's figures and many of them "
    "in Medicaid's too. Never add Medicare to Medicaid or CHIP enrollment."
)
ABROAD = (
    "The national figure includes the territories and people living abroad (568,830 in "
    "August 2026), so the states add up to less."
)
SMALL = (
    "Counties with few people can lead a ranking by percent. Give the number of "
    "beneficiaries beside it."
)
CONNECTICUT = (
    "Connecticut has its eight counties until 2021 and nine planning regions from 2022, "
    "with other borders. Do not compare across that change."
)
NO_COUNTY = "People whose county CMS does not know are in the state's figure only."
# How the names in CMS's list end.
COUNTY_KINDS = (
    "county", "parish", "municipio", "municipality", "city and borough", "borough",
    "city", "census area", "planning region", "island", "district",
)  # fmt: skip
_KIND = re.compile(rf" (?:{'|'.join(COUNTY_KINDS)})$", re.IGNORECASE)

NATIONAL = [Filter("BENE_GEO_LVL", "=", ["National"])]


def when(first: str, last: str) -> list[Filter]:
    """Rows from one period to another, by whole years unless it is one month."""
    if "-" not in first:
        month = Filter("MONTH", "=", ["Year"])
    elif first == last:
        month = Filter("MONTH", "=", [MONTHS[int(first[5:]) - 1]])
    else:
        month = Filter("MONTH", "<>", ["Year"])
    return [Filter("YEAR", "BETWEEN", [first[:4], last[:4]]), month]


def of_states(states: list[str]) -> list[Filter]:
    return [
        Filter("BENE_GEO_LVL", "=", ["State"]),
        Filter("BENE_STATE_DESC", "IN", states),
    ]


def of_counties(states: list[str]) -> list[Filter]:
    """The counties of these states, or every county for [""]."""
    level = [Filter("BENE_GEO_LVL", "=", ["County"])]
    return level if "" in states else [*level, Filter("BENE_STATE_DESC", "IN", states)]


async def _find_counties(wanted: list[tuple[str, str]], newest: int) -> dict[str, str]:
    """CMS's code of each county, and how the caller wrote it."""
    found: dict[str, str] = {}
    # Names and borders changed in some states, and one year in three shows them all.
    years = [str(year) for year in range(newest, FIRST_YEAR - 1, -3)]
    for state in dict.fromkeys(state for _, state in wanted):
        reply = await fetch_medicare(
            [
                *of_counties([state]),
                Filter("YEAR", "IN", years),
                Filter("MONTH", "=", ["Year"]),
            ]
        )
        names = {row.code: row.county for row in reply.rows if row.county != UNKNOWN}
        for text, _ in (pair for pair in wanted if pair[1] == state):
            codes = match_county(text, names)
            if len(codes) != 1:
                raise NotFound(_not_listed(text, state, names, codes))
            found[codes[0]] = f"{text}, {state}"
    return found


def match_county(text: str, names: dict[str, str]) -> list[str]:
    """Its code. "Harris" is enough, unless a city and a county share the name."""
    exact = [code for code, name in names.items() if plain(name) == plain(text)]
    if exact:
        return exact
    short = plain(_KIND.sub("", text))
    # "Baltimore County" is not "Baltimore City", but Louisiana's parishes and
    # Connecticut's old counties, written "Fairfield", are often called counties.
    city = text.lower().endswith(" city")
    return [
        code
        for code, name in names.items()
        if plain(_KIND.sub("", name)) == short
        and (short == plain(text) or name.lower().endswith(" city") == city)
    ]


def spellings(text: str) -> list[str]:
    """How CMS may write a county, for the scripts, by the rules of `match_county`."""
    if text.lower().endswith(" city"):
        return [text]
    short = _KIND.sub("", text)
    kinds = [kind for kind in COUNTY_KINDS if kind != "city" or short == text]
    return list(dict.fromkeys([text, short, *(f"{short} {kind}" for kind in kinds)]))


def _not_listed(text: str, state: str, names: dict[str, str], codes: list[str]) -> str:
    if codes:
        options = "; ".join(f"{names[code]}, {state}" for code in codes)
        return f"Several places in {state} are called {text!r}: {options}."
    start = plain(_KIND.sub("", text))[:4]
    near = [name for name in names.values() if plain(name).startswith(start)][:8]
    close = f" Close names: {'; '.join(near)}." if near else ""
    return (
        f"CMS has no county {text!r} in {state}.{close} 'all counties in {state}' "
        "lists them. Cities and metro areas are not in these data."
    )


def _name(row: MedicareCount) -> str:
    if row.county == "Total":
        return NATION if row.state == "National" else row.state
    return f"{row.county}, {row.state}"


def _percent(row: MedicareCount) -> float | None:
    part, whole = row.figures["medicare_advantage"], row.figures["beneficiaries"]
    return None if part is None or not whole else round(100 * part / whole, 1)


def _row(row: MedicareCount) -> MedicareRow:
    return MedicareRow(
        place=_name(row),
        period=row.period,
        medicare_advantage_percent=_percent(row),
        **row.figures,
    )


def check_ranking(
    rank_by: Measure | None, top: int | None, lowest: bool, selection: Selection
) -> int:
    keep = rows_to_keep(rank_by, top, lowest, Measure)
    if rank_by and keep > constants.MAX_ROWS:
        raise InvalidInput(f"top can be {constants.MAX_ROWS} at most.")
    if "" in selection.all_counties and not rank_by:
        raise InvalidInput(
            "There are over 3,200 counties. Use rank_by to get the first ones, one of: "
            f"{', '.join(get_args(Measure))}. Or ask for 'all counties in Texas'."
        )
    return keep


async def periods_of(frequency: Frequency) -> tuple[Reply, list[str]]:
    nation = await fetch_medicare(NATIONAL)
    monthly = frequency == "month"
    return nation, [r.period for r in nation.rows if ("-" in r.period) == monthly]


async def get_medicare(
    places: list[str] | None = None,
    frequency: Frequency = "month",
    start: str | None = None,
    end: str | None = None,
    rank_by: Measure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> MedicareResult:
    selection = read_places(places or [NATION])
    keep = check_ranking(rank_by, top, lowest, selection)
    start, end = check_dates(start, end, frequency)
    nation, known = await periods_of(frequency)
    named = selection.nation + len(selection.states) + len(selection.counties)
    few = named <= constants.FEW_PLACES and not selection.all_counties and not rank_by
    default = (
        constants.DEFAULT_YEARS if frequency == "year" else constants.DEFAULT_MONTHS
    )
    periods = choose(known, start, end, default if few else 1)
    if not periods:
        raise NotFound(
            f"CMS has nothing for those dates. The figures by {frequency} cover "
            f"{min(known)} to {max(known)}."
        )
    if rank_by and len(periods) > 1:
        raise InvalidInput(f"Give one {frequency} to rank by, as start and end.")
    # The largest state has 254 counties.
    if named * len(periods) > constants.MAX_ROWS or (
        selection.all_counties and len(periods) > constants.DEFAULT_MONTHS
    ):
        raise InvalidInput(_too_many(named * len(periods)))

    dates = when(periods[-1], periods[0])
    replies = [nation]
    rows = list(nation.rows) if selection.nation else []
    if selection.states:
        replies.append(await fetch_medicare([*of_states(selection.states), *dates]))
        rows += replies[-1].rows
    codes: dict[str, str] = {}
    if selection.counties:
        years = [int(row.period) for row in nation.rows if "-" not in row.period]
        codes = await _find_counties(selection.counties, max(years))
        level = Filter("BENE_GEO_LVL", "=", ["County"])
        chosen = Filter("BENE_FIPS_CD", "IN", list(codes))
        replies.append(await fetch_medicare([level, chosen, *dates]))
        rows += replies[-1].rows
    if selection.all_counties:
        counties = of_counties(selection.all_counties)
        replies.append(await fetch_medicare([*counties, *dates]))
        rows += [r for r in replies[-1].rows if r.county != UNKNOWN]

    rows = list({(r.code, _name(r), r.period): r for r in rows}.values())
    found = [_row(row) for row in rows if row.period in periods]
    total = len({row.place for row in found})
    if rank_by:
        found = _rank(found, rank_by, lowest)[:keep]
    else:
        found.sort(key=lambda row: row.beneficiaries or 0, reverse=True)
        found.sort(key=lambda row: row.period, reverse=True)
    if not found:
        why = f" {CONNECTICUT}" if "Connecticut" in codes_states(selection) else ""
        raise NotFound(f"CMS has no figure for those places and dates.{why}")
    if len(found) > constants.MAX_ROWS:
        raise InvalidInput(_too_many(len(found)))
    warnings = static_warnings(selection, frequency, rank_by)
    warnings += _gaps(selection, codes, rows, found, periods, bool(rank_by))
    return MedicareResult(
        rows=found,
        total_places=total,
        citation=(
            f"{constants.AGENCY}, Medicare Monthly Enrollment, data through "
            f"{max(row.period for row in nation.rows if '-' in row.period)}, "
            f"{constants.MEDICARE_PAGE}, retrieved "
            f"{replies[-1].provenance.queried_at:%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=[reply.provenance for reply in replies],
    )


async def whole_series(place: str) -> tuple[list[MedicareRow], list[Provenance]]:
    """Every month and year of one place, for check_answer."""
    selection = read_places([place])
    if selection.all_counties or len(selection.states) > 1:
        raise InvalidInput(f"Give one place, not {place!r}.")
    reply = await fetch_medicare(NATIONAL)
    if selection.states:
        reply = await fetch_medicare(of_states(selection.states))
    elif selection.counties:
        newest = max(int(row.period[:4]) for row in reply.rows)
        codes = await _find_counties(selection.counties, newest - 1)
        reply = await fetch_medicare(
            [
                Filter("BENE_GEO_LVL", "=", ["County"]),
                Filter("BENE_FIPS_CD", "IN", list(codes)),
            ]
        )
    if not reply.rows:
        raise NotFound(f"CMS has no figure for {place!r}.")
    return [_row(row) for row in reply.rows], [reply.provenance]


def _too_many(rows: int) -> str:
    size = f"That is {rows:,} rows, and the" if rows > constants.MAX_ROWS else "The"
    return (
        f"{size} limit is {constants.MAX_ROWS}. Ask for fewer places or periods, for "
        "years instead of months, or use rank_by to get the first places only."
    )


def codes_states(selection: Selection) -> set[str]:
    """The states whose counties are asked for."""
    return {state for _, state in selection.counties} | set(selection.all_counties)


def _rank(rows: list[MedicareRow], by: Measure, lowest: bool) -> list[MedicareRow]:
    valued = [(v, row) for row in rows if (v := getattr(row, by)) is not None]
    sign = 1 if lowest else -1
    return [row for _, row in sorted(valued, key=lambda p: (sign * p[0], p[1].place))]


def static_warnings(
    selection: Selection, frequency: Frequency, rank_by: Measure | None
) -> list[str]:
    """What holds whatever the figures are, so that the scripts can say it too."""
    warnings = [YEARLY] if frequency == "year" else []
    warnings += [KINDS, NEVER_ADD]
    if selection.nation:
        warnings.append(ABROAD)
    if selection.all_counties:
        warnings.append(NO_COUNTY)
        if rank_by == "medicare_advantage_percent":
            warnings.append(SMALL)
    if "Connecticut" in codes_states(selection):
        warnings.append(CONNECTICUT)
    if len(selection.states) == len(STATES):
        warnings.append(
            "'all states' has the 50 states, the District of Columbia and five "
            "territories. They differ in population: for a rate, divide with "
            "calc_per_person."
        )
    return warnings


def _gaps(
    selection: Selection,
    codes: dict[str, str],
    rows: list[MedicareCount],
    shown: list[MedicareRow],
    periods: list[str],
    ranked: bool,
) -> list[str]:
    warnings = []
    known = {(_name(row), row.period) for row in rows} | {
        (row.code, row.period) for row in rows
    }
    wanted = {name: name for name in selection.states} | codes
    missing = [
        f"{name} {period}"
        for key, name in wanted.items()
        for period in periods
        if (key, period) not in known
    ]
    if missing:
        warnings.append(f"CMS has no row for {', '.join(missing[:20])}.")
    counts = [row.figures for row in rows if row.period in periods]
    hidden = sum(None in figures.values() for figures in counts)
    if ranked and hidden:
        warnings.append(
            f"CMS hides some counts of {hidden:,} of the places, which are small. "
            "Those are not ranked."
        )
    elif any(None in row.model_dump().values() for row in shown):
        warnings.append(
            "Null means that CMS hides the count, because it is from 1 to 10 or would "
            "give such a count away. It is not zero."
        )
    return warnings
