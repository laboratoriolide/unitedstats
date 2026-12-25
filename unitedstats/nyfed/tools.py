from datetime import date

from fastmcp.tools import tool

from unitedstats.nyfed import client
from unitedstats.nyfed.constants import RateId
from unitedstats.nyfed.schemas import RatesResult, TargetChangesResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def nyfed_get_rates(
    rates: list[RateId],
    start_date: date | None = None,
    end_date: date | None = None,
) -> RatesResult:
    """Get daily U.S. overnight interest rates from the New York Fed, with citations.

    EFFR is the effective federal funds rate and comes with the Fed's target range.
    SOFR, BGCR and TGCR are the cost of overnight loans backed by Treasury securities
    (repo). OBFR is the overnight bank funding rate. SOFR30, SOFR90 and SOFR180 are
    compounded averages of SOFR, and SOFRINDEX its cumulative index. Without dates
    you get the newest value of each.
    Keywords: fed funds, policy rate, latest, current, history, monetary policy.
    """
    return await client.get_rates(rates, start_date, end_date)


@tool(annotations=READ_ONLY)
async def nyfed_get_target_changes(
    start_date: date | None = None, end_date: date | None = None
) -> TargetChangesResult:
    """List every change in the Fed's federal funds target, and the target now.

    Use it for when the Fed last raised or cut rates, how many times, and from what
    level. It goes back to July 2000, and without dates covers all of it. A decision
    shows about two days later: until then `current_low` and `current_high` are the old
    target, as of `covers_to`.
    Keywords: rate cut, rate hike, FOMC decision, target range, monetary policy.
    """
    return await client.get_target_changes(start_date, end_date)
