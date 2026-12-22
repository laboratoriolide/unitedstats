"""The MCP server."""

from fastmcp import FastMCP

from unitedstats.bls import tools as bls

mcp = FastMCP(
    "UnitedStats",
    instructions=(
        "US official statistics. Only the Bureau of Labor Statistics so far. "
        "Find a series ID with bls_search_series, then fetch values. Cite each "
        "figure with its series citation and reference period, and say when it "
        "is preliminary."
    ),
)
for function in (bls.bls_search_series, bls.bls_get_series, bls.bls_get_latest):
    mcp.add_tool(function)


def main() -> None:
    mcp.run()
