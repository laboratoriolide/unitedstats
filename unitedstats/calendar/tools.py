from typing import Annotated

from fastmcp.tools import tool
from pydantic import Field

from unitedstats.calendar import client
from unitedstats.calendar.schemas import CalendarResult


@tool(annotations={"readOnlyHint": True})
async def us_get_release_calendar(
    query: str | None = None,
    agency: client.Agency | None = None,
    from_date: str | None = None,
    days: Annotated[int, Field(ge=1, le=400)] | None = None,
) -> CalendarResult:
    """Get the dates when the next official US figures come out.

    Covers BLS (inflation, jobs report), BEA (GDP, personal income), the economic
    indicators of the Census Bureau (retail sales, housing starts, trade), and the
    Federal Reserve (interest rate decisions, industrial production, consumer credit).
    `query` takes a topic, such as "inflation", and returns its next releases. Without
    it, the result is every release of the next 14 days. `from_date` (2027-01-13) and
    `days` change the span. Times are Eastern.
    Keywords: when is the next CPI, release date, upcoming releases, schedule, economic
    calendar, when does it come out, next Fed meeting, this week.
    """
    return await client.get_calendar(query, agency, from_date, days)
