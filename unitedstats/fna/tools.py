from fastmcp.tools import tool

from unitedstats.fna import snap
from unitedstats.fna.schemas import SnapCostResult, SnapResult
from unitedstats.fna.snap import Frequency

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def fna_get_snap(
    places: list[str] | None = None,
    frequency: Frequency = "fiscal_year",
    start: str | None = None,
    end: str | None = None,
) -> SnapResult:
    """Get how many people and households get SNAP (food stamps), and their benefits.

    From USDA, for the nation, states, Guam and the Virgin Islands, since October 1988.
    `places` takes names or postal codes; "all states" lists them all, the one with
    most people first. `frequency` is fiscal_year (October to September) or month.
    `start` and `end` are fiscal years ('2025') or months ('2026-09'). Without them you
    get the last 5 years or 13 months, or only the newest for more than 3 places.
    Keywords: food stamps, food assistance, EBT, nutrition assistance, SNAP recipients,
    SNAP enrollment, participation, average benefit, welfare.
    """
    return await snap.get_snap(places, frequency, start, end)


@tool(annotations=READ_ONLY)
async def fna_get_snap_costs(
    start_year: int | None = None, end_year: int | None = None
) -> SnapCostResult:
    """Get what SNAP (food stamps) costs the federal government, by fiscal year.

    National figures from USDA since 1969: benefits, other costs such as state
    administration, the total, and the average number of people. Defaults to the last
    ten years. For states or months use fna_get_snap.
    Keywords: food stamp spending, SNAP budget, cost of the program, administrative
    costs, history of food stamps.
    """
    return await snap.get_costs(start_year, end_year)
