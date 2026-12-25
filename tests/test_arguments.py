"""No single call may hold up the server for everyone else."""

import asyncio
import time

import pytest
from fastmcp import Client

from unitedstats.census import acs, trade
from unitedstats.core import arguments
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.server import mcp


def error(name, **sent):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(
                "call_tool", {"name": name, "arguments": sent}, raise_on_error=False
            )

    result = asyncio.run(run())
    assert result.is_error
    return result.content[0].text


@pytest.mark.parametrize("year", [10**12, -(10**12), "1000000000000", 1e12])
def test_a_huge_year_is_refused_by_every_tool(year):
    text = error("census_get_trade", partners=["Ecuador"], end_year=year)
    assert "end_year is not a year" in text
    # reproduce_code holds the arguments of another tool.
    nested = {"partners": ["Ecuador"], "end_year": year}
    text = error("reproduce_code", tool_name="census_get_trade", arguments=nested)
    assert "end_year is not a year" in text


def test_a_year_in_a_list_is_checked():
    text = error("census_get_population", geographies=["Texas"], years=[2024, 10**12])
    assert "years is not a year" in text


def test_long_lists_and_text_are_refused():
    text = error("census_get_acs", variables=["B01003"], geographies=["Texas"] * 301)
    assert "geographies has 301 items, and the limit is 300" in text
    text = error("fhfa_search_places", query="a " * 6000)
    assert "query has 12,000 characters" in text


def test_ordinary_arguments_pass():
    arguments.check(
        {
            "years": [2018, "2019"],
            "start_year": None,
            "min_population": 40_000_000,
            "figures": [{"value": 40_200_000_000_000, "period": "FY2025"}],
        }
    )


def test_trade_reads_only_the_years_in_the_file():
    year = trade.Year("Ecuador", (1.0,) * 13, (2.0,) * 13)
    data = trade.TradeFile(rows={}, latest_year=2025, latest_month=12)
    started = time.monotonic()
    found = trade.observations({2024: year, 2025: year}, 1, 10**12, False, data)
    assert [o.period for o in found] == ["2025", "2024"]
    assert time.monotonic() - started < 1


def test_acs_search_takes_few_words():
    query = " ".join(f"word{i}" for i in range(acs.MAX_WORDS + 1))
    with pytest.raises(InvalidInput, match="at most 40 different words"):
        asyncio.run(acs.search(query, "1-year", 2024))


def test_repeated_acs_places_are_read_once():
    selection = acs.read_geographies(["Texas", "all counties"] * 100)
    assert selection == acs.Selection([], ["Texas"], [("050", "")])


@pytest.mark.parametrize(
    "tool, choice, years",
    [
        ("census_get_population", "percent_change", {"years": [2023], "vintage": 2025}),
        ("irs_get_state_income", "percent_of_agi", {"years": [2023]}),
        ("irs_get_state_migration", "net_people", {"years": [2023]}),
    ],
)
@pytest.mark.parametrize("cut", [{"top": 1}, {"lowest": True}])
def test_a_cut_without_a_ranking_is_refused(tool, choice, years, cut):
    text = error(tool, **cut)
    assert "need rank_by" in text and choice in text
    with pytest.raises(InvalidInput, match="need rank_by"):
        reproduce_code(tool, years | cut)
