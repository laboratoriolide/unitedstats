from fastmcp.tools import tool

from unitedstats.cms import medicaid, medicare
from unitedstats.cms.medicaid import Reports
from unitedstats.cms.medicare import Measure
from unitedstats.cms.places import Frequency
from unitedstats.cms.schemas import MedicaidResult, MedicareResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def cms_get_medicare_enrollment(
    places: list[str] | None = None,
    frequency: Frequency = "month",
    start: str | None = None,
    end: str | None = None,
    rank_by: Measure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> MedicareResult:
    """Get how many people are enrolled in Medicare, in the nation, a state or a county.

    From CMS records since 2013: all beneficiaries, Original Medicare against Medicare
    Advantage, people 65 or older and with a disability, Part D drug coverage, and those
    in both Medicare and Medicaid. `places` takes names or postal codes, "Harris County,
    Texas", "all states", "all counties in Texas" or "all counties"; the default is the
    United States. `frequency` is month, or year for the average of a year. `start` and
    `end` are months ('2026-08') or years ('2025'). Without them you get the last 13
    months or 5 years, or the newest one for more than 3 places. `rank_by` orders the
    places in one period and keeps the first `top` (10); `lowest` starts from the other
    end. It has no spending.
    Keywords: Medicare beneficiaries, Medicare enrollees, Medicare Advantage penetration,
    Part C, Part D, dual eligible, seniors on Medicare by county.
    """
    return await medicare.get_medicare(
        places, frequency, start, end, rank_by, top, lowest
    )


@tool(annotations=READ_ONLY)
async def cms_get_medicaid_enrollment(
    places: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    report: Reports = "latest",
) -> MedicaidResult:
    """Get how many people are enrolled in Medicaid and CHIP, by state and month.

    From the states' reports to CMS since June 2017, with the average of July to
    September 2013: the total, Medicaid, CHIP, children and adults. `places` takes names
    or postal codes, or "all states", the one with most people first; the default is the
    United States. `start` and `end` are months ('2026-08'). Without them you get the
    last 13 months, or the newest one for more than 3 places. Each month has a
    preliminary report and then an updated one, which are not comparable: `report` is
    latest, or preliminary to compare months up to the newest. It has no counties,
    spending, applications or renewals.
    Keywords: Medicaid enrollees, Children's Health Insurance Program, children on
    Medicaid, Medi-Cal, Medicaid unwinding, disenrollment, people on Medicaid.
    """
    return await medicaid.get_medicaid(places, start, end, report)
