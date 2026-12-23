"""The MCP server.

Clients see three tools: plan_query, search_tools and call_tool. Every other tool is
found with search_tools and run with call_tool, so the list stays short as agencies
are added.
"""

from fastmcp import FastMCP
from fastmcp.server.transforms.search import (
    BM25SearchTransform,
    serialize_tools_for_output_markdown,
)

from unitedstats.archive import tools as archive
from unitedstats.bls import tools as bls
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.treasury import tools as treasury

mcp = FastMCP(
    "UnitedStats",
    instructions=(
        "US official statistics from the Bureau of Labor Statistics (jobs, wages, "
        "prices) and the Treasury (federal debt and budget). Start "
        "with plan_query: it names the calls that answer a question. search_tools "
        "finds a single tool. Run either's tools with call_tool; calling them by "
        "their own name may fail. Cite each figure with its citation and "
        "reference period, and say when it is preliminary. Then offer "
        "reproduce_code, which writes a Python or R script for the same data. "
        "us_get_vintage gives a figure as it stood on a past date."
    ),
)
for function in (
    plan_query,
    reproduce_code,
    bls.bls_search_series,
    bls.bls_get_series,
    bls.bls_get_latest,
    treasury.treasury_get_debt,
    treasury.treasury_get_budget,
    treasury.treasury_get_budget_breakdown,
    treasury.treasury_get_interest_rates,
    treasury.treasury_get_interest_expense,
    archive.us_list_archive,
    archive.us_get_vintage,
):
    mcp.add_tool(function)
mcp.add_transform(
    BM25SearchTransform(
        always_visible=["plan_query"],
        search_result_serializer=serialize_tools_for_output_markdown,
    )
)


def main() -> None:
    mcp.run()
