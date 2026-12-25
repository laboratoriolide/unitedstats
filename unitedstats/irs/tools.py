from fastmcp.tools import tool

from unitedstats.irs import income, migration
from unitedstats.irs.constants import ItemName
from unitedstats.irs.schemas import (
    FlowsResult,
    IncomeRank,
    IncomeResult,
    MigrationRank,
    StateMigrationResult,
)

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def irs_get_state_income(
    states: list[str] | None = None,
    years: list[int] | None = None,
    items: list[ItemName] | None = None,
    by_income_class: bool = False,
    rank_by: IncomeRank | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> IncomeResult:
    """Get the income and federal income tax on tax returns, by state, from the IRS.

    Gives the number of returns, adjusted gross income (AGI), its average, and other
    lines of Form 1040: wages, capital gains, dividends, deductions, income tax,
    refunds, earned income credit. The default items are agi and income_tax.
    `states` takes TX, Texas, US or "all states"; the default is the United States.
    `years` are tax years from 2014; the default is the latest. `by_income_class`
    splits the returns by size of income, up to $1,000,000 or more. `rank_by` orders
    the states by one item in one year and keeps the first `top` (10); `lowest` starts
    from the other end. percent_of_agi with income_tax is the average tax rate.
    Keywords: tax returns filed, IRS, AGI, who pays income tax, millionaires, high
    earners, tax rate by state, taxpayers, Statistics of Income.
    """
    return await income.get_income(
        states or ["US"],
        years,
        items or ["agi", "income_tax"],
        by_income_class,
        rank_by,
        top,
        lowest,
    )


@tool(annotations=READ_ONLY)
async def irs_get_state_migration(
    states: list[str] | None = None,
    years: list[int] | None = None,
    rank_by: MigrationRank | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> StateMigrationResult:
    """Get how many taxpayers moved into and out of each state, and their income.

    From IRS tax returns filed in two years in a row: returns, people and adjusted
    gross income that arrived, left and the net, plus moves from and to abroad and
    within the state. `states` takes TX, Texas or "all states", the default. `years`
    are the year of the second return, from 2012: 2024 is 2023-2024. The default is
    the latest. `rank_by` orders the states in one year and keeps the first `top` (10);
    `lowest` with net_people or net_agi gives the biggest losses.
    Keywords: state-to-state migration, people moving, leaving California, income
    migration, wealth leaving, gaining or losing taxpayers, interstate moves.
    """
    return await migration.get_state_migration(
        states or ["all states"], years, rank_by, top, lowest
    )


@tool(annotations=READ_ONLY)
async def irs_get_migration_flows(
    state: str,
    other_states: list[str] | None = None,
    years: list[int] | None = None,
    rank_by: MigrationRank = "people_in",
    top: int = 10,
    lowest: bool = False,
) -> FlowsResult:
    """Get where people moving to a state come from, and where those leaving go.

    From IRS tax returns: for one state, the returns, people and adjusted gross income
    that arrived from and left for each other state, with the net. Without
    `other_states` it ranks the other states in one year by people_in (origins),
    people_out (destinations) or a net measure. With `other_states`, such as
    ["California"], it gives those only, for every year in `years`. `years` are the
    year of the second return, from 2012: 2024 is 2023-2024.
    Keywords: state-to-state migration flows, moving from California to Texas, origin
    and destination of movers, interstate migration.
    """
    return await migration.get_flows(state, other_states, years, rank_by, top, lowest)
