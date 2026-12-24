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
from unitedstats.cdc import tools as cdc
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

mcp = FastMCP(
    "UnitedStats",
    instructions=(
        "US official statistics from the Bureau of Labor Statistics (jobs, wages, "
        "prices) and the CDC (births and deaths). Start "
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
    cdc.cdc_get_birth_rates,
    cdc.cdc_get_death_rates,
    cdc.cdc_get_infant_maternal_mortality,
    cdc.cdc_get_birth_death_counts,
    cdc.cdc_get_deaths,
    cdc.cdc_get_state_death_rates,
    cdc.cdc_get_leading_causes,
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
