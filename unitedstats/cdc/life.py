"""Life expectancy at birth: data.cdc.gov for the early years, copies for the rest."""

from collections.abc import Sequence
from datetime import datetime
from functools import partial
from typing import Literal, NamedTuple

from unitedstats.cdc.client import (
    Request,
    chosen_or,
    fetch,
    number,
    places,
    text,
    window,
)
from unitedstats.cdc.constants import (
    LICENCE,
    LIFE_NATION,
    LIFE_STATES,
    NATION,
    NOTICE,
    STATES,
)
from unitedstats.cdc.life_tables import (
    COPIED_ON,
    NATION_REPORTS,
    NATION_YEARS,
    STATE_REPORTS,
    STATE_YEARS,
    Report,
)
from unitedstats.cdc.schemas import LifeResult, LifeRow
from unitedstats.core.errors import NotFound, UpstreamError
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together

Sex = Literal["Both sexes", "Male", "Female"]
SEXES: tuple[Sex, ...] = ("Both sexes", "Male", "Female")
UNITS = "years of life expectancy at birth"
FIRST_NATION, LAST_NATION = 1900, max(NATION_YEARS)
FIRST_STATES, LAST_STATES = min(LIFE_STATES), max(STATE_YEARS)
# The first year for which the nation's figure is copied and not downloaded.
FIRST_COPIED = min(NATION_YEARS)
EVERYWHERE = (NATION, *STATES)

MEANING = (
    "This is how long people born that year would live on average if the death rates of "
    "that year never changed. It is not a forecast of how long they will live."
)
PARTIAL = (
    "Before 1929 the figures cover only the states that registered deaths, not the "
    "whole country."
)
ERRORS = (
    "State figures are estimates, and `standard_error` shows how far off they may be. "
    "Do not say that one state is ahead of another if the gap is less than about three "
    "standard errors."
)


class Download(NamedTuple):
    # None for the nation's dataset, which holds many years.
    year: int | None
    request: Request


class Plan(NamedTuple):
    """What to download, what to take from the copies, and the years to keep."""

    first: int
    last: int
    downloads: list[Download]
    copied: list[LifeRow]
    # Where the copies come from.
    reports: list[Report]


def years(
    start: str | None, end: str | None, first: int, last: int, newest: int
) -> tuple[int, int]:
    chosen = window(start, end, "year", newest)
    if chosen.start is None and chosen.end is None:
        return last - newest + 1, last
    low = max(first, int(chosen.start or first))
    high = min(last, int(chosen.end or last))
    if low > high:
        raise NotFound(f"These figures cover {first} to {last}, and nothing else.")
    return low, high


def _copy(
    year: int, state: str, sexes: Sequence[str], printed: Sequence[float]
) -> list[LifeRow]:
    """Rows from the nation's three figures, or a state's three pairs."""
    step = len(printed) // len(SEXES)
    return [
        LifeRow(
            year=str(year),
            state=state,
            sex=sex,
            life_expectancy=printed[i * step],
            standard_error=printed[i * step + 1] if step == 2 else None,
        )
        for i, sex in enumerate(SEXES)
        if sex in sexes
    ]


def resolve_nation(sexes: list[Sex] | None, start: str | None, end: str | None) -> Plan:
    wanted = list(SEXES) if sexes is None else chosen_or(sexes, "")
    first, last = years(start, end, FIRST_NATION, LAST_NATION, 10)
    downloads = []
    if first < FIRST_COPIED:
        names = [sex.replace("sexes", "Sexes") for sex in wanted]
        filters = {"race": ["All Races"], "sex": names}
        downloads.append(Download(None, Request(LIFE_NATION, filters)))
    copied = range(max(first, FIRST_COPIED), last + 1)
    return Plan(
        first,
        last,
        downloads,
        [r for y in copied for r in _copy(y, NATION, wanted, NATION_YEARS[y])],
        [NATION_REPORTS[y] for y in copied],
    )


def resolve_states(
    states: list[str] | None,
    sexes: list[Sex] | None,
    start: str | None,
    end: str | None,
) -> Plan:
    names = places(EVERYWHERE if states is None else states, EVERYWHERE)
    wanted = chosen_or(sexes, "Both sexes")
    first, last = years(start, end, FIRST_STATES, LAST_STATES, 1)
    only_states = [name for name in names if name != NATION]
    downloads, copied, reports = [], [], []
    for year in range(first, last + 1):
        if NATION in names:
            copied += _copy(year, NATION, wanted, NATION_YEARS[year])
            reports.append(NATION_REPORTS[year])
        if not only_states:
            continue
        if year in LIFE_STATES:
            dataset = LIFE_STATES[year]
            filters = {
                dataset.fields[0]: only_states,
                "sex": [sex.replace("Both sexes", "Total") for sex in wanted],
            }
            downloads.append(Download(year, Request(dataset, filters)))
        else:
            for name in only_states:
                copied += _copy(year, name, wanted, STATE_YEARS[year][name])
            reports.append(STATE_REPORTS[year])
    return Plan(first, last, downloads, copied, reports)


async def _download(download: Download) -> tuple[list[LifeRow], Provenance]:
    raw, provenance = await fetch(download.request)
    rows = []
    for row in raw:
        sex = text(row, "sex")
        if download.year is None:
            year, state = text(row, "year"), NATION
            if int(year) >= FIRST_COPIED:
                continue
            value, error = number(row, "average_life_expectancy"), None
        else:
            place, _, figure, spread = download.request.dataset.fields
            year, state = str(download.year), text(row, place)
            value, error = number(row, figure), number(row, spread)
        rows.append(
            LifeRow(
                year=year,
                state=state,
                sex="Both sexes" if sex in ("Total", "Both Sexes") else sex,
                life_expectancy=value,
                standard_error=error,
            )
        )
    # One row for each place and sex asked for, so that none is missing unseen.
    if download.year is not None:
        expected = 1
        for values in download.request.filters.values():
            expected *= len(values)
        if len(rows) != expected:
            raise UpstreamError(
                f"CDC sent {len(rows)} rows for {download.year} instead of {expected}."
            )
    return rows, provenance


def warnings(plan: Plan, by_state: bool) -> list[str]:
    last = LAST_STATES if by_state else LAST_NATION
    found = [
        MEANING,
        (
            f"The newest year here is {last}, copied on {COPIED_ON}. CDC may have "
            "published a newer one since."
        ),
    ]
    if by_state:
        found.append(ERRORS)
    if plan.first < 1929:
        found.append(PARTIAL)
    if plan.reports:
        found.append(
            "CDC's open data site does not have every year, so these figures were copied "
            "from its reports, which the citation names."
        )
    return found


async def get_life(plan: Plan, by_state: bool) -> LifeResult:
    fetched = await together([partial(_download, d) for d in plan.downloads])
    rows = [*plan.copied, *(row for found, _ in fetched for row in found)]
    rows = [r for r in rows if plan.first <= int(r.year) <= plan.last]
    # The highest first within each year and sex, as a ranking.
    rows.sort(key=lambda r: (-int(r.year), r.sex, -(r.life_expectancy or 0), r.state))
    reports = list(dict.fromkeys(plan.reports))
    provenance = [p for _, p in fetched]
    provenance += [
        Provenance(
            source="cdc-reports",
            url=report.url,
            queried_at=datetime.fromisoformat(f"{COPIED_ON}T00:00:00Z"),
            cached=True,
            limits="Copied from the report; not read again for this call.",
            licence=LICENCE,
            notice=NOTICE,
        )
        for report in reports
    ]
    sources = [
        f"{d.request.dataset.title}, {d.request.dataset.page}" for d in plan.downloads
    ] + [f"{report.title}, {report.url}" for report in reports]
    retrieved = max(p.queried_at for p in provenance)
    return LifeResult(
        rows=rows,
        units=UNITS,
        provisional=False,
        citation=(
            "Centers for Disease Control and Prevention, National Center for Health "
            f"Statistics, {'; '.join(dict.fromkeys(sources))}. Retrieved {retrieved:%Y-%m-%d}."
        ),
        warnings=warnings(plan, by_state),
        provenance=provenance,
    )
