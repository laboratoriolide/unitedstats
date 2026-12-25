"""Moves between states, from the addresses on tax returns of two years in a row."""

from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput
from unitedstats.irs import constants, files
from unitedstats.irs.constants import STATES
from unitedstats.irs.files import ABROAD, OTHER_STATES, SAME_STATE, Loaded, Migration
from unitedstats.irs.schemas import (
    Flow,
    FlowsResult,
    MigrationRank,
    StateFlow,
    StateMigration,
    StateMigrationResult,
)

NOTE = (
    "Counts people on tax returns filed in both years, not everyone who moved: those "
    "who did not file in both years are missing. The address is the one on the return. "
    "The income is what movers reported on the return filed after the move, so it is "
    "not income one state lost or another gained. Abroad includes Puerto Rico, the "
    "other territories and military addresses."
)
MATCHING_WARNING = (
    "From 2022-2023 on, the IRS matches returns in a new way that includes about 5 "
    "percent more of them. Do not read the step from 2021-2022 to 2022-2023 as a "
    "change in how many people moved."
)
VOLATILE_WARNING = (
    "The counts from 2011-2012 to 2017-2018 jump in ways that real moves do not "
    "explain: moves between states drop to 4.5 million people in 2014-2015 and reach "
    "8.5 million in 2016-2017, against 6.2 to 7.0 million in the other years. A study "
    "advises against using them (DeWaard et al. 2021, "
    "https://doi.org/10.1007/s11113-021-09663-6). Do not describe a trend with them."
)
YEARS_WARNING = (
    "The IRS says that changes in how it processes returns can affect comparisons "
    "between years."
)
WITHHELD_WARNING = (
    "Null flows are withheld by the IRS, mostly for having fewer than 10 returns. "
    "They are small, not zero."
)


def period(year: int) -> str:
    return f"{year - 1}-{year}"


def net(arrived: Flow | None, left: Flow | None) -> Flow | None:
    if arrived is None or left is None:
        return None
    return Flow(
        returns=arrived.returns - left.returns,
        people=arrived.people - left.people,
        agi=arrived.agi - left.agi,
    )


def _measure(row: StateMigration | StateFlow, rank_by: MigrationRank) -> int | None:
    if rank_by == "people_in":
        return row.arrived.people if row.arrived else None
    if rank_by == "people_out":
        return row.left.people if row.left else None
    value: int | None = getattr(row.net, rank_by.removeprefix("net_"), None)
    return value


def _rank[T: (StateMigration, StateFlow)](
    rows: list[T], code: str, rank_by: MigrationRank, lowest: bool, top: int
) -> list[T]:
    sign = 1 if lowest else -1
    valued = [(v, row) for row in rows if (v := _measure(row, rank_by)) is not None]
    valued.sort(key=lambda pair: (sign * pair[0], getattr(pair[1], code)))
    return [row for _, row in valued[:top]]


async def _load(
    years: list[int] | None,
) -> tuple[list[int], list[Loaded[Migration]], list[Loaded[Migration]]]:
    def urls(year: int) -> list[str]:
        return [constants.migration_url(year, inflow) for inflow in (True, False)]

    last = await files.newest(
        constants.MIGRATION_KNOWN_YEAR, urls, files.parse_migration
    )
    asked = files.check_years(
        years,
        constants.MIGRATION_FIRST_YEAR,
        last,
        "Migration (by the year of the second return, so 2024 is 2023-2024)",
    )
    loaded = await files.load_all(
        [url for year in asked for url in urls(year)], files.parse_migration
    )
    return asked, loaded[::2], loaded[1::2]


def year_warnings(years: list[int]) -> list[str]:
    warnings = []
    if min(years) <= constants.LAST_VOLATILE_YEAR:
        warnings.append(VOLATILE_WARNING)
    if len(years) > 1:
        warnings.append(YEARS_WARNING)
        if min(years) < constants.NEW_MATCHING_YEAR <= max(years):
            warnings.append(MATCHING_WARNING)
    return warnings


def _citations(years: list[int], *flows: list[Loaded[Migration]]) -> list[str]:
    return [
        f"Internal Revenue Service, Statistics of Income, Migration Data, "
        f"{period(year)}, {file.url}, retrieved {file.retrieved_at:%Y-%m-%d}."
        for year, *pair in zip(years, *flows, strict=True)
        for file in pair
    ]


def check_top(top: int) -> None:
    if top < 1:
        raise InvalidInput("top must be 1 or more.")


def check_one_year(years: list[int], reason: str) -> None:
    if len(years) > 1:
        raise InvalidInput(reason)


RANK_ONE_YEAR = "Rank one year at a time."
FLOWS_ONE_YEAR = "Give other_states to compare several years."


async def get_state_migration(
    states: list[str],
    years: list[int] | None,
    rank_by: MigrationRank | None,
    top: int | None,
    lowest: bool,
) -> StateMigrationResult:
    codes, _ = files.read_states(states, STATES)
    keep = rows_to_keep(rank_by, top, lowest, MigrationRank)
    if rank_by:
        check_one_year(sorted(set(years or [])), RANK_ONE_YEAR)
    asked, inflows, outflows = await _load(years)
    if len(codes) * len(asked) > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is more than {constants.MAX_ROWS} rows. Ask for fewer years."
        )

    rows = []
    for year, inflow, outflow in zip(asked, inflows, outflows, strict=True):
        for code in codes:
            into, out = inflow.value[code], outflow.value[code]
            arrived, left, stayed = into[OTHER_STATES], out[OTHER_STATES], into[code]
            balance = net(arrived, left)
            # parse_migration makes sure that these are there.
            assert arrived and left and stayed and balance
            rows.append(
                StateMigration(
                    state=code,
                    name=STATES[code],
                    period=period(year),
                    arrived=arrived,
                    left=left,
                    net=balance,
                    arrived_from_abroad=into.get(ABROAD),
                    left_abroad=out.get(ABROAD),
                    moved_within_state=into.get(SAME_STATE),
                    stayed=stayed,
                )
            )
    if rank_by:
        rows = _rank(rows, "state", rank_by, lowest, keep)
    return StateMigrationResult(
        rows=rows,
        total_states=len(codes),
        note=NOTE,
        warnings=year_warnings(asked),
        citations=_citations(asked, inflows, outflows),
        provenance=[
            file.provenance("irs-soi-migration")
            for pair in zip(inflows, outflows, strict=True)
            for file in pair
        ],
    )


def read_flows(
    state: str, other_states: list[str] | None, top: int
) -> tuple[str, list[str]]:
    codes, everything = files.read_states([state], STATES)
    if everything:
        raise InvalidInput("Give one state. irs_get_state_migration has them all.")
    check_top(top)
    others, _ = files.read_states(other_states or ["all states"], STATES)
    others = [code for code in others if code != codes[0]]
    if not others:
        raise InvalidInput("other_states has to name a different state.")
    return codes[0], others


async def get_flows(
    state: str,
    other_states: list[str] | None,
    years: list[int] | None,
    rank_by: MigrationRank,
    top: int,
    lowest: bool,
) -> FlowsResult:
    code, others = read_flows(state, other_states, top)
    if not other_states:
        check_one_year(sorted(set(years or [])), FLOWS_ONE_YEAR)
    asked, inflows, outflows = await _load(years)
    if len(others) * len(asked) > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is more than {constants.MAX_ROWS} rows. Ask for fewer years."
        )

    rows = []
    for year, inflow, outflow in zip(asked, inflows, outflows, strict=True):
        for other in others:
            # Recent files leave a withheld flow out instead of marking it.
            arrived = inflow.value[code].get(other)
            left = outflow.value[code].get(other)
            rows.append(
                StateFlow(
                    other_state=other,
                    name=STATES[other],
                    period=period(year),
                    arrived=arrived,
                    left=left,
                    net=net(arrived, left),
                )
            )
    warnings = year_warnings(asked)
    withheld = [row.name for row in rows if row.net is None]
    if not other_states:
        rows = _rank(rows, "other_state", rank_by, lowest, top)
        if withheld:
            warnings.append(
                f"Not ranked, because the IRS withholds one of the two flows: "
                f"{', '.join(withheld)}. Those flows are small, not zero."
                if rank_by.startswith("net_")
                else WITHHELD_WARNING
            )
    elif withheld:
        warnings.append(WITHHELD_WARNING)
    return FlowsResult(
        state=code,
        name=STATES[code],
        rows=rows,
        total_states=len(others),
        note=NOTE,
        warnings=warnings,
        citations=_citations(asked, inflows, outflows),
        provenance=[
            file.provenance("irs-soi-migration")
            for pair in zip(inflows, outflows, strict=True)
            for file in pair
        ],
    )
