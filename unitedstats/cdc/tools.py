from fastmcp.tools import tool

from unitedstats.cdc import counts, life, rates, state_rates
from unitedstats.cdc.constants import BirthTopic, Cause, FinalCause, Race
from unitedstats.cdc.schemas import (
    CountResult,
    DeathsResult,
    LeadingResult,
    LifeResult,
    RateResult,
    StateRateResult,
)

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def cdc_get_birth_rates(
    topics: list[BirthTopic] | None = None,
    races: list[Race] | None = None,
    span: rates.Span = "12-month",
    start: str | None = None,
    end: str | None = None,
) -> RateResult:
    """Get US birth and fertility rates by month, provisional, from the CDC.

    National only, since January 2019. The general fertility rate by default. Other
    topics are birth rates by age of mother, teen births, preterm births, low
    birthweight and cesarean deliveries. Write start and end as '2026-08'; without
    them you get the 12 newest months.
    Keywords: births, birth rate, fertility, teen pregnancy, premature babies,
    c-section.
    """
    return await rates.get_rates(
        rates.resolve_births(topics, races, span, start, end),
        rates.birth_warnings(span),
    )


@tool(annotations=READ_ONLY)
async def cdc_get_death_rates(
    causes: list[Cause] | None = None,
    races: list[Race] | None = None,
    span: rates.Span = "12-month",
    start: str | None = None,
    end: str | None = None,
) -> RateResult:
    """Get US death rates by cause and month, provisional, from the CDC.

    National only, since January 2019, adjusted for age. All causes together by
    default. Write start and end as '2026-08'; without them you get the 12 newest
    months. For states use cdc_get_state_death_rates.
    Keywords: mortality, cause of death, heart disease, cancer, stroke, diabetes,
    COVID-19, drug overdose, opioids, suicide, homicide, firearm, gun deaths.
    """
    return await rates.get_rates(
        rates.resolve_deaths(causes, races, span, start, end),
        rates.death_warnings(causes, span),
    )


@tool(annotations=READ_ONLY)
async def cdc_get_infant_maternal_mortality(
    kind: rates.Kind = "infant",
    start: str | None = None,
    end: str | None = None,
) -> RateResult:
    """Get US infant or maternal mortality rates, provisional, from the CDC.

    National only, for the 12 months ending in each month since January 2019. 'infant'
    includes neonatal deaths and the main causes; 'maternal' includes the mother's age.
    Write start and end as '2026-08'.
    Keywords: infant mortality, baby deaths, SIDS, maternal mortality, deaths in
    childbirth, pregnancy.
    """
    return await rates.get_rates(
        rates.resolve_infant_maternal(kind, start, end),
        rates.infant_maternal_warnings(kind),
    )


@tool(annotations=READ_ONLY)
async def cdc_get_birth_death_counts(
    measure: counts.Measure = "births",
    states: list[str] | None = None,
    span: rates.Span = "1-month",
    start: str | None = None,
    end: str | None = None,
) -> CountResult:
    """Get the number of births, deaths or infant deaths by month and state of residence.

    From the CDC, provisional, and only from January 2023 to June 2024 when last
    checked. The nation by default; `states` takes full names. '12-month' totals exist
    for the nation only: the one of '2023-12' is calendar 2023. For newer deaths use
    cdc_get_deaths.
    Keywords: how many babies were born, number of births by state.
    """
    return await counts.get_counts(measure, states, span, start, end)


@tool(annotations=READ_ONLY)
async def cdc_get_deaths(
    states: list[str] | None = None,
    frequency: counts.Frequency = "month",
    start: str | None = None,
    end: str | None = None,
) -> DeathsResult:
    """Get the number of deaths by month or year, for the US and each state.

    From the CDC, since January 2020, updated every week and provisional. All causes,
    plus deaths involving COVID-19, pneumonia and influenza. The nation by default;
    `states` takes full names. Write start and end as '2026-11' or '2026'.
    Keywords: how many people died, death toll, covid deaths, flu deaths.
    """
    return await counts.get_deaths(states, frequency, start, end)


@tool(annotations=READ_ONLY)
async def cdc_get_state_death_rates(
    states: list[str] | None = None,
    causes: list[Cause] | None = None,
    rate_type: state_rates.RateType = "Age-adjusted",
    span: state_rates.Span = "12-month",
    start: str | None = None,
    end: str | None = None,
) -> StateRateResult:
    """Get death rates by state and cause, by quarter, provisional, from the CDC.

    From the first quarter of 2023 to the third of 2025, when CDC stopped updating it.
    Every state and all causes together by default, for the newest quarter. Write start
    and end as '2025-Q3'.
    Keywords: compare states, state mortality, heart disease by state, overdose by
    state, suicide by state, gun deaths by state.
    """
    return await state_rates.get_state_rates(
        states, causes, rate_type, span, start, end
    )


@tool(annotations=READ_ONLY)
async def cdc_get_leading_causes(
    states: list[str] | None = None,
    causes: list[FinalCause] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> LeadingResult:
    """Get final yearly deaths for the ten leading causes, by state, 1999 to 2017.

    From the CDC, with the number of deaths and the rate adjusted for age. The nation
    in 2017 by default; `states` takes full names. Write start and end as '2017'.
    Keywords: leading causes of death, what do people die of, number of cancer deaths,
    history of mortality.
    """
    return await counts.get_leading(states, causes, start, end)


@tool(annotations=READ_ONLY)
async def cdc_get_life_expectancy(
    sexes: list[life.Sex] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> LifeResult:
    """Get US life expectancy at birth by sex and year, 1900 to 2025, from the CDC.

    Final figures for the nation: both sexes, men and women. The 10 newest years by
    default. Write start and end as '2025'. For states use
    cdc_get_state_life_expectancy.
    Keywords: how long do Americans live, average lifespan, longevity, age at death,
    gap between men and women, history since 1900.
    """
    return await life.get_life(life.resolve_nation(sexes, start, end), False)


@tool(annotations=READ_ONLY)
async def cdc_get_state_life_expectancy(
    states: list[str] | None = None,
    sexes: list[life.Sex] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> LifeResult:
    """Get life expectancy at birth by state and year, 2018 to 2024, from the CDC.

    Final figures with their standard errors. By default every state and the nation, in
    the newest year, for both sexes together, ordered from highest to lowest. `states`
    takes full names, and `sexes` can add men and women. Write start and end as '2024'.
    Keywords: which state lives longest, shortest lifespan by state, longevity, rank
    states.
    """
    return await life.get_life(life.resolve_states(states, sexes, start, end), True)
