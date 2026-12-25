"""Refugee arrivals, grants of asylum, removals and returns."""

import asyncio
from typing import Literal

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.dhs import constants, countries, flow_tables
from unitedstats.dhs.constants import TOP, TOTAL
from unitedstats.dhs.encounters import Frequency
from unitedstats.dhs.flow_schemas import FlowPeriod, FlowResult, NationalityFlow
from unitedstats.dhs.flow_tables import (
    ASYLUM,
    NOT_COUNTRIES,
    REFUGEES,
    REMOVALS,
    REMOVALS_EDITION,
    Counts,
    Group,
    fiscal_year,
)

Protection = Literal["refugees", "asylum"]
PROTECTION: dict[Protection, Group] = {"refugees": REFUGEES, "asylum": ASYLUM}
DEFAULT_YEARS = 5
DEFAULT_MONTHLY_YEARS = 2

# In the words of the footnotes of each table, of the flow reports for 2024 on
# refugees and asylees, and of the key metrics on repatriations. Read 2026-12-25.
DEFINITIONS = {
    "refugee_arrivals": (
        "People admitted as refugees, by the date they arrived. They applied from "
        "outside the US. It leaves out people granted asylum."
    ),
    "asylum_grants": (
        "People granted asylum, affirmatively or defensively. They applied in the US or "
        "on arriving. It is not the number who applied, and leaves out relatives who "
        "join them later. DHS prints this total for all nationalities together; for "
        "one, it is the sum of the two rounded parts."
    ),
    "affirmative_asylum": (
        "Granted by U.S. Citizenship and Immigration Services to people who were not in "
        "removal proceedings, and their spouses and children included in the case."
    ),
    "defensive_asylum": (
        "Granted by an immigration judge of the Department of Justice to people in "
        "removal proceedings."
    ),
    "removals": (
        "Confirmed departures of inadmissible or deportable people based on an order of "
        "removal, which has consequences if they come back. Those completed by ICE and "
        "by CBP."
    ),
    "enforcement_returns": (
        "Confirmed departures of inadmissible or deportable people without an order of "
        "removal, such as voluntary returns and departures. Until fiscal 2008 it holds "
        "every return."
    ),
    "administrative_returns": (
        "Ship crew kept on board for lack of a visa, from fiscal 2009. In fiscal 2018 "
        "to 2023 it also has people let to withdraw their application for admission at "
        "a port of entry, so those years do not compare with the others."
    ),
    "title_42_expulsions": (
        "Expulsions on public health grounds under Title 42, from March 20, 2020 to "
        "May 11, 2023. They are neither removals nor returns. The yearbook does not give "
        "them by nationality; the monthly figures and dhs_get_border_encounters do."
    ),
    "all_repatriations": (
        "The sum DHS prints of removals, both kinds of returns and expulsions. The "
        "yearbook has it only for all nationalities together."
    ),
}
ROUNDED = (
    "DHS rounds every figure to the nearest 10. So 0 can stand for up to 4, and parts "
    "may not add up to the total."
)
NATIONALITY = (
    "Fiscal years run from October 1 to September 30, and until 1975 from July 1 to "
    "June 30. Nationality is not country of birth or the country people were sent to."
)
UNKNOWN = "DHS counts people from the Palestinian Territories under Unknown."
EVENTS = "These count events, not people: someone removed twice in a year counts twice."
DEPORTATIONS = (
    "'Deportation' is not a category of these tables. It usually means removals, and "
    "some people add enforcement returns: say which one the figure is. ICE and CBP "
    "publish counts of their own that differ from these."
)
PRELIMINARY = (
    "Figures by month, and those after the last yearbook with removals, are preliminary. "
    "DHS estimates the part of CBP in them from its records. They have no row for a "
    "nationality with no more than 4 in the period, which is null here."
)
SMALL = " The yearbook puts nationalities with few people in 'All other countries'."
CHANGED_YEAR = "Fiscal 1976 has 15 months, because DHS moved the end of the year."
DEFINED = {
    "refugees": ("refugee_arrivals",),
    "asylum": ("asylum_grants", "affirmative_asylum", "defensive_asylum"),
    "removals": tuple(REMOVALS.columns.values()),
}


def warnings(name: str) -> list[str]:
    """What always goes with the figures of 'refugees', 'asylum' or 'removals'."""
    own = [EVENTS, DEPORTATIONS] if name == "removals" else [UNKNOWN]
    return [ROUNDED, NATIONALITY, *own]


def _add_asylum(counts: Counts) -> None:
    """The total by nationality, which DHS prints only for everyone."""
    affirmative, defensive = counts["affirmative_asylum"], counts["defensive_asylum"]
    for name in affirmative.keys() & defensive.keys() - {TOTAL}:
        counts["asylum_grants"][name] = {
            period: None if None in (one, two) else (one or 0) + (two or 0)
            for period, one in affirmative[name].items()
            for two in [defensive[name].get(period)]
        }


def _years(
    periods: set[str], start: int | None, end: int | None, default: int
) -> list[str]:
    """The periods of the fiscal years asked for, newest first."""
    known = {fiscal_year(period) for period in periods}
    last = max(known) if end is None else end
    first = min(last, max(known)) - default + 1 if start is None else start
    found = [p for p in periods if first <= fiscal_year(p) <= last]
    if not found:
        raise InvalidInput(f"The figures cover fiscal {min(known)} to {max(known)}.")
    return sorted(found, reverse=True)


def _build(
    counts: Counts,
    regions: set[str],
    names: list[str] | None,
    periods: list[str],
    unfinished: dict[str, str],
    preliminary: set[str],
) -> list[NationalityFlow]:
    # In the order of the tables, without repeats.
    known = list(dict.fromkeys(name for rows in counts.values() for name in rows))
    first = next(iter(counts))
    if names is None:
        ranked = [n for n in counts[first] if n not in {*regions, *NOT_COUNTRIES}]
        # The newest whole year that has countries: the totals start much earlier.
        year = next(
            (
                p
                for p in sorted(periods, key=lambda p: p in unfinished)
                if any(counts[first][n].get(p) is not None for n in ranked)
            ),
            periods[0],
        )
        ranked.sort(key=lambda n: -(counts[first][n].get(year) or 0))
        chosen = [TOTAL, *(n for n in ranked[:TOP] if counts[first][n].get(year))]
    else:
        chosen = list(dict.fromkeys(countries.find(n, known, SMALL) for n in names))
    results = []
    for name in chosen:
        listed = []
        for period in periods:
            found = {k: rows.get(name, {}).get(period) for k, rows in counts.items()}
            if any(count is not None for count in found.values()):
                listed.append(
                    FlowPeriod(
                        period=period,
                        counts=found,
                        preliminary=period in preliminary,
                        months=unfinished.get(period),
                    )
                )
        if not listed:
            years = sorted({p for r in counts.values() for p in r.get(name, {})})
            raise NotFound(
                f"DHS prints no figure for {name} in the years asked for"
                + (f": it does from {years[0]} to {years[-1]}." if years else ".")
            )
        results.append(NationalityFlow(nationality=name, periods=listed))
    return results


async def get_protection(
    kind: Protection, names: list[str] | None, start: int | None, end: int | None
) -> FlowResult:
    names = countries.check(names)
    group = PROTECTION[kind]
    loaded = await flow_tables.load(group)
    counts = {k: dict(loaded.counts[k]) for k in DEFINED[kind]}
    if kind == "asylum":
        _add_asylum(counts)
    periods = _years(set(counts[DEFINED[kind][0]][TOTAL]), start, end, DEFAULT_YEARS)
    tables = [group.by_year, *group.by_nationality.values()]
    return FlowResult(
        title=group.by_year.title,
        definitions={k: DEFINITIONS[k] for k in counts},
        nationalities=_build(counts, loaded.regions, names, periods, {}, set()),
        warnings=warnings(kind),
        files=loaded.urls,
        citation=(
            f"Source: {_office()}, {group.by_year.edition} Yearbook of Immigration "
            f"Statistics, Tables {_numbers(tables)}, {tables[0].url}, retrieved "
            f"{loaded.retrieved_at:%Y-%m-%d}."
        ),
        provenance=_provenance(
            "dhs-yearbook-of-immigration-statistics",
            tables[0].url,
            loaded,
        ),
    )


async def get_removals(
    names: list[str] | None, frequency: Frequency, start: int | None, end: int | None
) -> FlowResult:
    names = countries.check(names)
    loaded, (metrics, workbook) = await asyncio.gather(
        flow_tables.load(REMOVALS), flow_tables.load_metrics()
    )
    yearly = frequency == "fiscal_year"
    counts: Counts = {}
    preliminary: set[str] = set()
    for kind in DEFINED["removals"]:
        rows = {n: dict(r) for n, r in loaded.counts[kind].items()} if yearly else {}
        for name, values in metrics.counts[kind].items():
            # The yearbook wins for the years it has: it came out later.
            kept = {
                period: value
                for period, value in values.items()
                if period.startswith("FY") == yearly
                and (not yearly or fiscal_year(period) > REMOVALS_EDITION)
            }
            rows[name] = rows.get(name, {}) | kept
            preliminary |= kept.keys()
        counts[kind] = rows
    periods = _years(
        set(counts["removals"][TOTAL]),
        start,
        end,
        DEFAULT_YEARS if yearly else DEFAULT_MONTHLY_YEARS,
    )
    latest = max(p for p in metrics.counts["removals"][TOTAL] if p[:2] != "FY")
    notes = warnings("removals")
    if preliminary & set(periods):
        notes.append(PRELIMINARY)
        last = f"FY{REMOVALS_EDITION}"
        before = metrics.counts["removals"][TOTAL].get(last)
        after = loaded.counts["removals"][TOTAL].get(last)
        if before and after:
            notes.append(
                "They were counted at another date than the yearbook, so the two do "
                f"not match: for fiscal {REMOVALS_EDITION} they have {before:,} "
                f"removals, and the yearbook {after:,}."
            )
    if fiscal_year(periods[0]) >= fiscal_year(latest):
        notes.append(
            f"The newest figures that DHS lists end in {latest}. Later months are not "
            "published there: say so, and do not estimate them."
        )
    if "FY1976" in periods:
        notes.append(CHANGED_YEAR)
    tables = [REMOVALS.by_year, *REMOVALS.by_nationality.values()]
    yearbook = (
        f"{REMOVALS_EDITION} Yearbook of Immigration Statistics, Tables "
        f"{_numbers(tables)}, {tables[0].url}"
    )
    key_metrics = (
        "Key Homeland Security Metrics, DHS Repatriations, data through "
        f"{latest}, {workbook}"
    )
    used = [yearbook] if set(periods) - preliminary else []
    used += [key_metrics] if set(periods) & preliminary else []
    return FlowResult(
        title="DHS removals, returns and expulsions",
        definitions={k: DEFINITIONS[k] for k in counts},
        nationalities=_build(
            counts,
            loaded.regions,
            names,
            periods,
            metrics.unfinished,
            preliminary,
        ),
        warnings=notes,
        files=[*loaded.urls, workbook],
        citation=(
            f"Source: {_office()}, {'; and '.join(used)}, retrieved "
            f"{loaded.retrieved_at:%Y-%m-%d}."
        ),
        provenance=_provenance(
            "dhs-removals-and-returns",
            tables[0].url if len(used) == 2 or used[0] == yearbook else workbook,
            loaded,
        ),
    )


def _office() -> str:
    return (
        "U.S. Department of Homeland Security, Office of Homeland Security Statistics"
    )


def _numbers(tables: list[flow_tables.Table]) -> str:
    return ", ".join(str(n) for n in sorted(table.number for table in tables))


def _provenance(source: str, url: str, loaded: flow_tables.Loaded) -> Provenance:
    return Provenance(
        source=source,
        url=url,
        queried_at=loaded.retrieved_at,
        cached=loaded.cached,
        limits=f"At most {constants.MAX_COUNTRIES} nationalities per call.",
        licence=constants.LICENCE,
        notice=constants.NOTICE,
    )
