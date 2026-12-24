from fastmcp.tools import tool

from unitedstats.dhs import encounters, yearbook
from unitedstats.dhs.constants import Border, Measure
from unitedstats.dhs.encounters import Frequency
from unitedstats.dhs.schemas import ClassResult, EncountersResult, YearbookResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def dhs_get_immigration(
    measure: Measure,
    countries: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> YearbookResult:
    """Get new green cards or naturalizations by country of birth and fiscal year.

    permanent_residents counts people who got a green card; naturalizations counts
    people who became US citizens. `countries` takes countries (Ecuador), regions
    (South America) or Total. Without it you get the total and the 10 countries with
    the most in the last year. Fiscal years 2015 to 2024.
    Keywords: immigration, immigrants, lawful permanent residents, LPR, new citizens,
    citizenship, naturalized, country of origin, top countries, DHS yearbook.
    """
    return await yearbook.get_years(measure, countries, start_year, end_year)


@tool(annotations=READ_ONLY)
async def dhs_get_green_card_classes(countries: list[str] | None = None) -> ClassResult:
    """Get how people got their green cards, by country of birth, in fiscal 2024.

    Splits new lawful permanent residents into relatives of US citizens, family and
    employment preferences, the diversity lottery, and refugees and asylees. Takes
    the same `countries` as dhs_get_immigration.
    Keywords: class of admission, category, family-based, employment-based, work,
    visa lottery, reason.
    """
    return await yearbook.get_classes(countries)


@tool(annotations=READ_ONLY)
async def dhs_get_border_encounters(
    citizenships: list[str] | None = None,
    border: Border = "all",
    frequency: Frequency = "fiscal_year",
    start_fiscal_year: int | None = None,
) -> EncountersResult:
    """Get border encounters by citizenship, by month or fiscal year, from CBP.

    Counts Border Patrol apprehensions, people found inadmissible at ports of entry
    and Title 42 expulsions. `border` is the southwest (Mexican) or northern
    (Canadian) land border, other (air, sea and the interior) or all. Without
    `citizenships` you get the total and the 10 with the most. Starts in fiscal 2021;
    by default the last three complete years and the current one.
    Keywords: migrants, illegal crossings, border crossings, arrests at the border,
    southwest border, Customs and Border Protection, Ecuador, Mexico, Venezuela.
    """
    return await encounters.get_encounters(
        citizenships, border, frequency, start_fiscal_year
    )
