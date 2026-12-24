from fastmcp.tools import tool

from unitedstats.cdc import counts, rates, state_rates
from unitedstats.cdc.constants import BirthTopic, Cause, FinalCause, Race
from unitedstats.cdc.schemas import (
    CountResult,
    DeathsResult,
    LeadingResult,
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
        [rates.span_warning(span)],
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
    warnings = [rates.span_warning(span), rates.AGE_ADJUSTED]
    if causes and len(causes) > 1:
        warnings.append(rates.OVERLAP)
    return await rates.get_rates(
        rates.resolve_deaths(causes, races, span, start, end), warnings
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
        [
            rates.TWELVE_MONTHS,
            "The units differ between rows: per 1,000 or per 100,000 live births.",
        ],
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
