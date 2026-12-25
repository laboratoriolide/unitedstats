import re
import textwrap
from collections.abc import Callable
from typing import Any, Literal

from fastmcp.tools import tool
from pydantic import ValidationError

from unitedstats.bls import scripts as bls
from unitedstats.calc import scripts as calc
from unitedstats.cdc import life_scripts
from unitedstats.cdc import scripts as cdc
from unitedstats.census import scripts as census
from unitedstats.census.indicator_scripts import indicator_scripts
from unitedstats.census.population_scripts import population_scripts
from unitedstats.core.errors import InvalidInput
from unitedstats.core.messages import find_name
from unitedstats.dhs import scripts as dhs
from unitedstats.ers import scripts as ers
from unitedstats.fdic import scripts as fdic
from unitedstats.fema import scripts as fema
from unitedstats.fhfa import scripts as fhfa
from unitedstats.frb import scripts as frb
from unitedstats.irs import scripts as irs
from unitedstats.noaa import scripts as noaa
from unitedstats.nyfed import scripts as nyfed
from unitedstats.phillyfed import scripts as phillyfed
from unitedstats.reproduce.schemas import Language, ReproductionCode, Script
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
    "cdc_get_life_expectancy": life_scripts.nation_scripts,
    "cdc_get_state_life_expectancy": life_scripts.state_scripts,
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
    "noaa_get_climate": noaa.climate_scripts,
    "noaa_rank_places": noaa.ranking_scripts,
    "phillyfed_get_payroll_revisions": phillyfed.revisions_scripts,
}


INSTALL = {"python": "pip install {}", "r": "install.packages(c({}))"}
# The title and the source, which every script starts with.
HEADER = re.compile(r"(?:#.*\n)+")


def _complete(result: ReproductionCode, script: Script) -> Script:
    """Adds what a script needs to be used without this server: its packages, and the
    units and warnings of the figures."""
    names = script.packages
    if script.language == "r":
        packages = ", ".join(f'"{name}"' for name in names)
    else:
        packages = " ".join(names)
    lines = [f"# Packages: {INSTALL[script.language].format(packages)}", "#"]
    lines += ["# Before using the figures:"]
    for note in result.notes:
        # It also joins lines, so no text can leave the comment.
        lines += textwrap.wrap(
            note,
            88,
            initial_indent="# - ",
            subsequent_indent="#   ",
            break_long_words=False,
            break_on_hyphens=False,
        )
    header = HEADER.match(script.code)
    assert header, "a script starts with its title"
    code = header[0] + "\n".join([*lines, ""]) + script.code[header.end() :]
    # A folder for each tool, so that no script overwrites the raw files of another.
    return script.model_copy(
        update={"code": code.replace("data/raw", f"data/raw/{result.tool}")}
    )


@tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def reproduce_code(
    tool_name: str,
    arguments: dict[str, Any],
    language: Language | Literal["all"] = "all",
) -> ReproductionCode:
    """Get a Python or R script that fetches the same data from the agency.

    Use it to move a result into an analysis script, replicate a figure or check it
    without this server. Pass the name of the data tool and the arguments you called
    it with. The scripts need no API key. Their first lines say the packages, the units
    and the warnings of the figures. There is none for census_get_report_table,
    nyfed_get_target_changes and us_get_vintage.
    """
    name = find_name(tool_name, BUILDERS)
    if name is None:
        raise InvalidInput(
            f"No script for {tool_name!r}. Tools with scripts: {', '.join(BUILDERS)}. "
            "A census_get_report_table result links to its Excel file in provenance."
        )
    try:
        result = BUILDERS[name](**arguments)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise InvalidInput(f"Wrong arguments for {name}: {problems}") from exc
    scripts = [
        _complete(result, script)
        for script in result.scripts
        if language in ("all", script.language)
    ]
    return result.model_copy(update={"scripts": scripts})
