from collections.abc import Callable
from typing import Any, Literal

from fastmcp.tools import tool
from pydantic import ValidationError

from unitedstats.bls import scripts as bls
from unitedstats.calc import scripts as calc
from unitedstats.cdc import scripts as cdc
from unitedstats.census import scripts as census
from unitedstats.census.indicator_scripts import indicator_scripts
from unitedstats.census.population_scripts import population_scripts
from unitedstats.core.errors import InvalidInput
from unitedstats.dhs import scripts as dhs
from unitedstats.ers import scripts as ers
from unitedstats.fdic import scripts as fdic
from unitedstats.fema import scripts as fema
from unitedstats.fhfa import scripts as fhfa
from unitedstats.fna import scripts as fna
from unitedstats.frb import scripts as frb
from unitedstats.irs import scripts as irs
from unitedstats.noaa import scripts as noaa
from unitedstats.nyfed import scripts as nyfed
from unitedstats.reproduce.schemas import Language, ReproductionCode
from unitedstats.treasury import scripts as treasury
from unitedstats.usaspending import scripts as usaspending

# Data tool -> function that takes the tool's own arguments and writes its scripts.
BUILDERS: dict[str, Callable[..., ReproductionCode]] = {
    "bls_get_series": bls.series_scripts,
    "bls_get_latest": bls.latest_scripts,
    "calc_real_values": calc.real_scripts,
    "calc_per_person": calc.per_person_scripts,
    "calc_acs_total": calc.acs_total_scripts,
    "cdc_get_birth_rates": cdc.birth_rate_scripts,
    "cdc_get_death_rates": cdc.death_rate_scripts,
    "cdc_get_infant_maternal_mortality": cdc.infant_maternal_scripts,
    "cdc_get_birth_death_counts": cdc.count_scripts,
    "cdc_get_deaths": cdc.deaths_scripts,
    "cdc_get_state_death_rates": cdc.state_rate_scripts,
    "cdc_get_leading_causes": cdc.leading_scripts,
    "census_get_trade": census.trade_scripts,
    "census_get_acs": census.acs_scripts,
    "census_get_population": population_scripts,
    "census_get_indicators": indicator_scripts,
    "nyfed_get_rates": nyfed.rates_scripts,
    "treasury_get_debt": treasury.debt_scripts,
    "treasury_get_budget": treasury.budget_scripts,
    "treasury_get_budget_breakdown": treasury.breakdown_scripts,
    "treasury_get_interest_rates": treasury.rates_scripts,
    "treasury_get_interest_expense": treasury.interest_scripts,
    "usaspending_get_awards": usaspending.awards_scripts,
    "usaspending_rank_awards": usaspending.rank_scripts,
    "fhfa_get_house_prices": fhfa.prices_scripts,
    "fhfa_rank_house_prices": fhfa.ranking_scripts,
    "fdic_get_bank_financials": fdic.financials_scripts,
    "fdic_get_industry": fdic.industry_scripts,
    "fdic_get_failures": fdic.failures_scripts,
    "fdic_get_local_deposits": fdic.deposits_scripts,
    "frb_get_series": frb.series_scripts,
    "dhs_get_immigration": dhs.immigration_scripts,
    "dhs_get_green_card_classes": dhs.class_scripts,
    "dhs_get_border_encounters": dhs.encounter_scripts,
    "fema_get_disaster_totals": fema.totals_scripts,
    "fema_search_disasters": fema.disasters_scripts,
    "irs_get_state_income": irs.income_scripts,
    "irs_get_state_migration": irs.state_migration_scripts,
    "irs_get_migration_flows": irs.flows_scripts,
    "ers_get_food_prices": ers.prices_scripts,
    "ers_get_food_price_forecasts": ers.forecasts_scripts,
    "ers_get_farm_finances": ers.farm_scripts,
    "ers_get_food_security": ers.security_scripts,
    "fna_get_snap": fna.snap_scripts,
    "fna_get_snap_costs": fna.cost_scripts,
    "noaa_get_climate": noaa.climate_scripts,
    "noaa_rank_places": noaa.ranking_scripts,
}


@tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def reproduce_code(
    tool_name: str,
    arguments: dict[str, Any],
    language: Language | Literal["all"] = "all",
) -> ReproductionCode:
    """Get a Python or R script that fetches the same data from the agency.

    Use it to move a result into an analysis script, replicate a figure or check it
    without this server. Pass the name of the data tool and the arguments you called
    it with. The scripts need no API key.
    """
    builder = BUILDERS.get(tool_name)
    if builder is None:
        raise InvalidInput(
            f"No script for {tool_name!r}. Tools with scripts: {', '.join(BUILDERS)}. "
            "A census_get_report_table result links to its Excel file in provenance."
        )
    try:
        result = builder(**arguments)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise InvalidInput(f"Wrong arguments for {tool_name}: {problems}") from exc
    if language == "all":
        return result
    return result.model_copy(
        update={"scripts": [s for s in result.scripts if s.language == language]}
    )
