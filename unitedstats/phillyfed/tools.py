from fastmcp.tools import tool

from unitedstats.phillyfed import client
from unitedstats.phillyfed.schemas import RevisionsResult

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
