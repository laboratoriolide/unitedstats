"""Reads IRS figures again for check_answer."""

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.irs import constants, income, migration
from unitedstats.irs.schemas import FlowsResult, StateMigrationResult

Read = tuple[ReadSeries, list[Provenance]]
THOUSANDS = "Thousands of U.S. dollars"
INCOME_UNITS = {
    "amount": THOUSANDS,
    "average": "U.S. dollars",
    "percent_of_agi": "Percent",
    "returns_with_item": "Tax returns",
    "all_returns": "Tax returns",
    "individuals": "People",
}
FLOW_UNITS = {"people": "People", "returns": "Tax returns", "agi": THOUSANDS}
FLOWS = ("arrived", "left", "net")
STATE_FLOWS = ("arrived_from_abroad", "left_abroad", "moved_within_state", "stayed")
WITHHELD = "The IRS withholds it, mostly for having fewer than 10 returns."


def _years(wanted: Wanted, first: int, newest: int) -> list[int]:
    """The years to read besides the newest one."""
    years = {parts(period).year for period in wanted.periods}
    if wanted.changes:
        years |= {year - 1 for year in years}
    return sorted(year for year in years if first <= year < newest)


async def _income(rest: str, wanted: Wanted) -> Read:
    name, column, state = split_id(rest, 3, "'income/wages/amount/Texas'")
    chosen = pick(name, constants.ITEMS, "income item")
    item = next(i for i in constants.ITEMS if i == chosen)
    field = pick(column, INCOME_UNITS, "column")
    results = [await income.get_income([state], None, [item], False, None, None, False)]
    if len(results[0].rows) != 1:
        raise InvalidInput(f"Name one state, not {state!r}.")
    years = _years(wanted, constants.INCOME_FIRST_YEAR, results[0].rows[0].year)
    if years:
        results.append(
            await income.get_income([state], years, [item], False, None, None, False)
        )
    series = ReadSeries(
        {
            str(row.year): ReadObservation(getattr(row, field))
            for result in results
            for row in result.rows
        },
        units=INCOME_UNITS[field],
        place=results[0].rows[0].name,
    )
    return series, [p for result in results for p in result.provenance]


async def _migration(rest: str, wanted: Wanted) -> Read:
    form = "'migration/net_people/Texas' or 'migration/net_people/Texas/California'"
    name, state, *other = (part.strip() for part in f"{rest}/".split("/")[:3])
    others = [o for o in other if o]
    if not name or not state:
        raise InvalidInput(f"{rest!r} is not a series_id. Write it as {form}.")
    flows = FLOWS if others else FLOWS + STATE_FLOWS
    measure = pick(name, [f"{f}_{u}" for f in flows for u in FLOW_UNITS], "measure")
    flow, _, unit = measure.rpartition("_")

    async def read(years: list[int] | None) -> StateMigrationResult | FlowsResult:
        if others:
            return await migration.get_flows(
                state, others, years, "net_people", 1, False
            )
        return await migration.get_state_migration([state], years, None, None, False)

    results = [await read(None)]
    if len(results[0].rows) != 1:
        raise InvalidInput(f"Name one state, not {state!r}.")
    newest = parts(results[0].rows[0].period).year
    years = _years(wanted, constants.MIGRATION_FIRST_YEAR, newest)
    if years:
        results.append(await read(years))
    observations = {}
    for result in results:
        for row in result.rows:
            found = getattr(row, flow)
            observations[row.period] = (
                ReadObservation(getattr(found, unit))
                if found
                else ReadObservation(None, footnotes=(WITHHELD,))
            )
    first = results[0]
    place = first.name if isinstance(first, FlowsResult) else first.rows[0].name
    series = ReadSeries(observations, units=FLOW_UNITS[unit], place=place)
    return series, [p for result in results for p in result.provenance]


async def _read(series_id: str, wanted: Wanted) -> Read:
    kinds = {"income": _income, "migration": _migration}
    form = "'income/wages/amount/Texas' or 'migration/net_people/Texas'"
    kind, rest = split_id(series_id, 2, form)
    return await kinds[pick(kind, kinds, "kind of IRS series")](rest, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
