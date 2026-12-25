from fastmcp.tools import tool

from unitedstats.fema import client
from unitedstats.fema.client import OrderBy
from unitedstats.fema.constants import DeclarationType, GroupBy
from unitedstats.fema.schemas import DisastersResult, TotalsResult

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def fema_get_disaster_totals(
    group_by: list[GroupBy] | None = None,
    states: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    incident_types: list[str] | None = None,
    declaration_types: list[DeclarationType] | None = None,
) -> TotalsResult:
    """Count the disasters FEMA declared and add up its aid, by year, state or type.

    group_by takes any of 'year' (the default), 'state' and 'incident_type'; ['state']
    ranks the states by aid, and [] gives one total. Years are those of the declaration, from 1953. `states` takes names
    or codes, such as 'Texas' or 'PR'. `incident_types` takes FEMA's names, such as
    'Hurricane', 'Flood', 'Fire', 'Tornado' or 'Severe Storm'.
    Keywords: FEMA, federal disaster aid, disaster relief, emergency declarations,
    individual assistance, public assistance, hazard mitigation, natural disasters.
    """
    return await client.get_totals(
        ["year"] if group_by is None else group_by,
        states,
        start_year,
        end_year,
        incident_types,
        declaration_types,
    )


@tool(annotations=READ_ONLY)
async def fema_search_disasters(
    query: str | None = None,
    states: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    incident_types: list[str] | None = None,
    declaration_types: list[DeclarationType] | None = None,
    order_by: OrderBy = "newest",
    limit: int = 20,
) -> DisastersResult:
    """List disasters declared by FEMA, each with its date, state and aid.

    `query` is part of the name, such as 'Helene', or a disaster number, such as '4827'.
    'Hurricane Helene' also finds the states where FEMA calls it a tropical storm.
    Names of storms repeat over the years, so give the year too.
    order_by 'largest' puts the disasters with the most aid first.
    Keywords: hurricane, wildfire, flood, tornado, earthquake, storm, COVID-19, major
    disaster declaration, most expensive disasters, which disasters hit a state.
    """
    return await client.search_disasters(
        query,
        states,
        start_year,
        end_year,
        incident_types,
        declaration_types,
        order_by,
        limit,
    )
