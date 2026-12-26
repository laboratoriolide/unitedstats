"""Newly worded questions that judge only the plan: the tool and its arguments.

The other questions were in view while plan_query was corrected, so they no longer say
how it does with a question it has not met. Both groups here were written on 2026-12-25
from the list of tools alone, before reading the planner's words or running any of
them. FIRST scored 42 of 60 and was then corrected against. SECOND was run only after
that: 37 of 60, and 33 on the code from before. Those are its fair scores, because its
faults were corrected afterwards. To measure again, write a new group.

What is left of them is one question for each tool and language, plus any that alone
reaches some code of the planner. The rest repeated what these check.
"""

import json
import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Fresh:
    text: str
    # Tools that would answer it. Empty: the server has no data, and has to say so.
    tools: tuple[str, ...] = ()
    # Patterns that the arguments of one of those steps must all hold.
    needs: tuple[str, ...] = ()


def fault(question: Fresh, plan: dict[str, Any]) -> str:
    """What is wrong with the plan, or nothing."""
    steps = [step for topic in plan["topics"] for step in topic["steps"]]
    named = list(dict.fromkeys(step["tool"] for step in steps))
    if not question.tools:
        # With no topic at all, the plan tells the client that nothing matched.
        silent = steps and not plan["not_covered"]
        return f"has no data, but names {', '.join(named)}" if silent else ""
    right = [step for step in steps if step["tool"] in question.tools]
    if not right:
        wanted = " or ".join(question.tools)
        return f"wants {wanted}, names {', '.join(named) or 'no tool'}"
    given = [json.dumps(step["arguments"], ensure_ascii=False) for step in right]
    if any(all(re.search(n, text) for n in question.needs) for text in given):
        return ""
    return f"{right[0]['tool']} without {' and '.join(question.needs)}: {given[0]}"


ACS = ("census_get_acs", "census_search_acs")
BLS = ("bls_get_series", "bls_get_latest")
COUNTY = ("census_get_small_areas",)
INDICATORS = ("census_get_indicators",)
REPORT = ("census_get_report_table",)

FIRST = (
    Fresh(
        "How much is a typical apartment to rent in Colorado?", ACS, ("Colorado|rent",)
    ),
    Fresh("Are layoffs going up?", BLS, ("LDL",)),
    Fresh("What share of kids in Mississippi are poor?", COUNTY, ("Mississippi",)),
    Fresh("How many Californians are on food stamps?", ("fna_get_snap",), ("Calif",)),
    Fresh("What do food stamps cost taxpayers each year?", ("fna_get_snap_costs",)),
    Fresh("Do women still outlive men in the US?", ("cdc_get_life_expectancy",)),
    Fresh(
        "In which state do people live the shortest lives?",
        ("cdc_get_state_life_expectancy",),
    ),
    Fresh(
        "How many jobs did the government first say were added in August 2024?",
        ("phillyfed_get_payroll_revisions",),
        ("2024-08",),
    ),
    Fresh(
        "Was economic growth in the first quarter of 2025 revised later?",
        ("phillyfed_get_gdp_revisions",),
        ("2025-?Q1",),
    ),
    Fresh("How much did shoppers spend in stores last month?", INDICATORS),
    Fresh("What percentage of Americans own their home?", (*INDICATORS, *ACS)),
    Fresh("How many Americans go without health coverage?", REPORT, ("health",)),
    Fresh("What does a 10-year Treasury note yield?", ("frb_get_series",)),
    Fresh("When is the next jobs report?", ("us_get_release_calendar",)),
    Fresh("How does the Census Bureau decide who is poor?", ("us_search_docs",)),
    Fresh("How much do we buy from Vietnam?", ("census_get_trade",), ("Vietnam",)),
    Fresh(
        "How many Colombians became Americans in 2022?",
        ("dhs_get_immigration",),
        ("naturalizations", "Colombia", "2022"),
    ),
    Fresh(
        "How many Venezuelans did the Border Patrol stop in fiscal 2023?",
        ("dhs_get_border_encounters",),
        ("Venezuela",),
    ),
    Fresh(
        "Which Texas counties had the driest summer in 2022?",
        ("noaa_rank_places",),
        ("county", "precipitation", "summer", "2022"),
    ),
    Fresh(
        "How many wildfires has FEMA declared in California since 2015?",
        ("fema_get_disaster_totals", "fema_search_disasters"),
        ("California", "2015", "Fire"),
    ),
    Fresh("How big is Bank of America?", ("fdic_search_banks",), ("Bank of America",)),
    Fresh(
        "Which banks dominate in Dallas County, Texas?",
        ("fdic_get_local_deposits",),
        ("Dallas",),
    ),
    Fresh(
        "How much federal money goes to Alaska?",
        ("usaspending_get_awards", "usaspending_rank_awards"),
        ("Alaska",),
    ),
    Fresh(
        "How many New Yorkers moved to Florida?",
        ("irs_get_migration_flows",),
        ("New York|Florida",),
    ),
    Fresh(
        "What did people in Connecticut pay in federal income tax in 2021?",
        ("irs_get_state_income",),
        ("Connecticut", "2021"),
    ),
    Fresh(
        "Which states have the best schools?",
        ("nces_compare_states",),
        ("reading", "4"),
    ),
    Fresh("How much do Iowa farmers earn?", ("ers_get_farm_finances",), ("Iowa",)),
    Fresh("Which crimes are most common in the US?", ("bjs_get_victimization",)),
    Fresh("¿Cuánto subió el alquiler en el último año?", BLS, ("SEHA|SAH",)),
    Fresh("¿Qué condado de Texas es el más pobre?", COUNTY, ("Texas",)),
    Fresh("¿Cuántas personas reciben cupones de alimentos?", ("fna_get_snap",)),
    Fresh(
        "¿Cómo van los estudiantes de cuarto grado en lectura?",
        ("nces_get_test_scores",),
        ("reading", "4"),
    ),
    Fresh(
        "¿Cuántos años vive en promedio una persona en Hawái?",
        ("cdc_get_state_life_expectancy",),
        ("Hawaii",),
    ),
    Fresh(
        "¿Cuántos empleos dijo primero el gobierno que se crearon en marzo de 2025?",
        ("phillyfed_get_payroll_revisions",),
        ("2025-03",),
    ),
    Fresh("¿Cómo van las ventas de las tiendas?", INDICATORS),
    Fresh("¿Cuánta gente no tiene seguro médico?", REPORT, ("health",)),
    Fresh("¿Cuándo sale el próximo dato de inflación?", ("us_get_release_calendar",)),
    Fresh(
        "¿Cuánto le vende Estados Unidos a Ecuador?",
        ("census_get_trade",),
        ("Ecuador",),
    ),
    Fresh(
        "¿Cuántos ecuatorianos recibieron la residencia en 2023?",
        ("dhs_get_immigration",),
        ("permanent_residents", "Ecuador", "2023"),
    ),
    Fresh(
        "¿Cuántos ecuatorianos detuvo la patrulla fronteriza?",
        ("dhs_get_border_encounters",),
        ("Ecuador",),
    ),
    Fresh("¿Cuántos ecuatorianos viven en Nueva Jersey?", ACS, ("New Jersey",)),
    Fresh(
        "¿Cuánto llovió en Oregón en 2021?",
        ("noaa_get_climate",),
        ("Oregon", "precipitation", "2021"),
    ),
    Fresh("¿Cuánto debe el gobierno de Estados Unidos?", ("treasury_get_debt",)),
    Fresh(
        "¿Cuánto gastó el gobierno en defensa en 2026?",
        ("treasury_get_budget_breakdown",),
    ),
    Fresh("¿Cuántos bancos quebraron en 2010?", ("fdic_get_failures",), ("2010",)),
    Fresh(
        "¿A qué estados se muda la gente de California?",
        ("irs_get_migration_flows",),
        ("California", "people_out"),
    ),
    Fresh(
        "¿Cuántas personas murieron por sobredosis?",
        ("cdc_get_death_rates", "cdc_get_state_death_rates"),
        ("overdose",),
    ),
    Fresh(
        "¿Cuánto subieron las casas en Arizona?",
        ("fhfa_get_house_prices",),
        ("AZ|Ariz",),
    ),
    Fresh("¿Cuántas armas se venden en Estados Unidos?"),
)

SECOND = (
    Fresh(
        "How many children in Los Angeles County, California are poor?",
        COUNTY,
        ("Los Angeles",),
    ),
    Fresh(
        "How many people crossed the northern border illegally?",
        ("dhs_get_border_encounters",),
        ("northern",),
    ),
    Fresh(
        "What do people in Seattle's King County, Washington earn?",
        (*COUNTY, *BLS),
        ("King|53033",),
    ),
    Fresh("How many children are uninsured?", (*REPORT, *ACS)),
    Fresh(
        "Was last winter warm in Minnesota?",
        ("noaa_get_climate",),
        ("Minnesota", "winter"),
    ),
    Fresh(
        "How much has FEMA given to Louisiana since 2005?",
        ("fema_get_disaster_totals",),
        ("Louisiana", "2005"),
    ),
    Fresh(
        "Which federal agency hands out the most grants?",
        ("usaspending_rank_awards",),
        ("agency",),
    ),
    Fresh("Is Illinois losing taxpayers?", ("irs_get_state_migration",), ("Illinois",)),
    Fresh(
        "How much did the government take in from corporate taxes in fiscal 2025?",
        ("treasury_get_budget_breakdown",),
        ("2025",),
    ),
    Fresh(
        "How much do corn growers sell?",
        ("ers_get_farm_finances", "ers_search_farm_series"),
    ),
    Fresh(
        "¿Cuánto gasta el gobierno en ayudas para comprar comida?",
        ("fna_get_snap_costs",),
    ),
    Fresh(
        "¿Quiénes viven más, los hombres o las mujeres?", ("cdc_get_life_expectancy",)
    ),
    Fresh(
        "¿Cuánto creció la economía según el primer cálculo del segundo trimestre de 2024?",
        ("phillyfed_get_gdp_revisions",),
        ("2024-?Q2",),
    ),
    Fresh("¿Cuánta gente es dueña de su vivienda?", (*INDICATORS, *ACS)),
    Fresh("¿Cómo se mide el desempleo?", ("us_search_docs",)),
    Fresh(
        "¿Cuánto paga el gobierno de intereses por su deuda?",
        ("treasury_get_interest_expense", "treasury_get_budget_breakdown"),
    ),
    Fresh("¿Subió la Fed los intereses en 2026?", ("nyfed_get_target_changes",)),
    Fresh(
        "¿Cuánto deben los estadounidenses en tarjetas de crédito?",
        ("frb_get_series",),
        ("DTCTLR",),
    ),
    Fresh(
        "¿Cuántos nacimientos hubo en Florida?",
        ("cdc_get_birth_death_counts", "census_get_population"),
        ("Florida",),
    ),
)
