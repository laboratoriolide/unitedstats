import re

from fastmcp.tools import tool

from unitedstats.bea import constants, national, regional, request
from unitedstats.bea.files import fetch
from unitedstats.bea.schemas import (
    LineInfo,
    NationalResult,
    StateResult,
    TableInfo,
    TableLines,
    TableSearch,
)

READ_ONLY = {"readOnlyHint": True}
MAX_MATCHES = 12
MAX_LINES_SHOWN = 4
# Everyday words for the tables most questions need. They also break ties.
HEADLINE = {
    "T10101": "gdp growth rate economic growth economy",
    "T10105": "gdp nominal size economy current dollars",
    "T10106": "gdp real level economy",
    "T20100": "saving savings rate income after tax disposable",
    "T20307": "pce inflation core prices",
    "T20600": "saving savings rate income monthly",
    "T20804": "pce inflation core price index fed monthly",
    "T70100": "gdp per capita per person",
    "SARPP": "",
    "SARPI": "",
    "SAINC1": "",
    "SQINC1": "",
    "SAGDP2": "",
    "SAGDP9": "",
    "SQGDP11": "",
}
SKIPPED_WORDS = {"the", "of", "and", "in", "by", "for", "a", "to", "us", "table"}


def _words(text: str) -> set[str]:
    words = re.findall(
        r"[a-z0-9]+", text.lower().replace("gross domestic product", "gdp")
    )
    return {w.removesuffix("s") for w in words} - SKIPPED_WORDS


@tool(annotations=READ_ONLY)
async def bea_search_tables(query: str) -> TableSearch:
    """Find the BEA table for GDP, income, spending or prices, for the US or by state.

    Searches the titles and lines of every national accounts (NIPA) table and the
    titles of the state tables. Then use bea_get_table for the nation or
    bea_get_state_data for states.
    Keywords: gross domestic product, economy, personal income, saving rate, consumer
    spending, corporate profits, investment, PCE inflation, regional price parities,
    cost of living by state.
    """
    wanted = _words(query)
    tables, _ = await fetch(constants.TABLE_REGISTER)
    register, _ = await fetch(constants.SERIES_REGISTER)
    lines = national.read_register(register.content)

    scored: list[tuple[float, TableInfo]] = []
    for table, title in national.read_tables(tables.content).items():
        hits = wanted & _words(f"{table} {title} {HEADLINE.get(table, '')}")
        by_line = [(len(wanted & _words(x.label)), x) for x in lines.get(table, [])]
        best = max((score for score, _ in by_line), default=0)
        score = 2 * len(hits) + best + (0.5 if table in HEADLINE else 0)
        if hits or best:
            shown = [x for n, x in by_line if n == best and n][:MAX_LINES_SHOWN]
            info = TableInfo(
                table=table,
                title=title,
                covers="nation",
                matching_lines=[
                    LineInfo(line=x.line, label=x.label, units=national.units(x))
                    for x in shown
                ],
            )
            scored.append((score, info))
    for table, (title, *extra) in constants.REGIONAL_TABLES.items():
        # Any question about states should lean to these tables.
        hits = wanted & _words(f"{table} {title} {' '.join(extra)} state")
        if hits:
            score = 2 * len(hits) + (0.5 if table in HEADLINE else 0)
            info = TableInfo(
                table=table, title=title, covers="states", matching_lines=[]
            )
            scored.append((score, info))
    scored.sort(key=lambda pair: -pair[0])
    return TableSearch(
        matches=[info for _, info in scored[:MAX_MATCHES]],
        note=(
            "bea_list_lines shows every line of a table. Pass a 'nation' table to "
            "bea_get_table and a 'states' table to bea_get_state_data."
        ),
    )


@tool(annotations=READ_ONLY)
async def bea_list_lines(table: str) -> TableLines:
    """List the numbered lines of a BEA table, with their units.

    Takes a national table (T10101 or 1.1.1) or a state table (SAINC1, SARPP).
    Keywords: rows, components, industries, line code.
    """
    if request.is_regional(table):
        return await regional.get_lines(table)
    return await national.get_lines(table)


@tool(annotations=READ_ONLY)
async def bea_get_table(
    table: str,
    lines: list[int] | None = None,
    frequency: constants.Frequency = "Q",
    last_n: int = 4,
    start_year: int | None = None,
    end_year: int | None = None,
) -> NationalResult:
    """Get US national accounts figures from BEA: GDP, income, spending, PCE prices.

    `table` is an ID (T10101) or a number (1.1.1). `lines` picks rows; without it you
    get the whole table. `frequency` is A, Q or M. You get the newest `last_n` periods,
    or the years you give. The figures are the current ones: BEA overwrites earlier
    estimates.
    Keywords: real GDP growth, economic growth, economy, personal income, saving rate,
    consumer spending, investment, exports, corporate profits, core PCE inflation.
    """
    window = request.window(last_n, start_year, end_year)
    return await national.get_table(table, lines, frequency, window)


@tool(annotations=READ_ONLY)
async def bea_get_state_data(
    table: str,
    line: int,
    states: list[str] | None = None,
    last_n: int = 1,
    start_year: int | None = None,
    end_year: int | None = None,
    percent_change: bool = False,
) -> StateResult:
    """Get BEA figures by state: income, GDP, consumer spending, price levels.

    One line of one table, such as SAINC1 (personal income), SARPI (income adjusted
    for prices), SARPP (price levels) or SQGDP11 (GDP growth). `states` takes names or
    postal codes, or BEA regions; without it you get every state, ranked from highest
    to lowest. `percent_change` adds the change from the period before.
    Keywords: state GDP, per capita income, cost of living by state, regional price
    parity, which state is highest, lowest, richest, most expensive, ranking.
    """
    window = request.window(last_n, start_year, end_year)
    return await regional.get_states(table, line, states, window, percent_change)
