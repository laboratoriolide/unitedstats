from fastmcp.tools import tool

from unitedstats.phillyfed import client, gdp
from unitedstats.phillyfed.schemas import GrowthResult, RevisionsResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def phillyfed_get_payroll_revisions(
    months: list[str] | None = None,
    as_of: str | None = None,
    every_version: bool = False,
) -> RevisionsResult:
    """Get how many jobs BLS first said were added in a month, and each revision.

    National nonfarm payroll jobs, seasonally adjusted, as every jobs report since
    December 1964 gave them. For each month (2026-09) it returns the change and the
    level in the first three reports and in the newest one of the file. With as_of
    (2026-11) it returns only what stood after the report published that month. With
    every_version it returns each version that changed, for a few months at a time.
    Without months you get the last six. The newest report can be missing, because the
    file is updated at the end of each month.
    Keywords: payroll revisions, revised jobs, originally reported job growth, first
    estimate, initial jobs report, benchmark revision, real-time vintage employment.
    """
    return await client.get_revisions(months, as_of, every_version)


@tool(annotations=READ_ONLY)
async def phillyfed_get_gdp_revisions(
    quarters: list[str] | None = None,
    as_of: str | None = None,
    every_version: bool = False,
) -> GrowthResult:
    """Get how fast BEA first said real GDP grew in a quarter, and each revision.

    For each quarter (2026-Q3) it returns growth at an annual rate in the first
    (advance), second and third estimates, and in the newest version of the file. With
    as_of (2026-11) it returns only what stood in the middle of that month, since
    November 1965. With every_version it returns each version that changed. Without
    quarters you get the last four. It is not a source of current GDP: the file is
    updated once a month, so BEA may have published a newer estimate.
    Keywords: GDP revisions, advance estimate, second estimate, third estimate, first
    GDP report, originally reported economic growth, real-time vintage GDP, GNP.
    """
    return await gdp.get_growth(quarters, as_of, every_version)
