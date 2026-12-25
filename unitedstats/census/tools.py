from typing import Literal

from fastmcp.tools import tool

from unitedstats.census import (
    acs,
    county_business,
    population,
    small_area,
    trade,
    variables,
)
from unitedstats.census import indicators as economic
from unitedstats.census import report as reports
from unitedstats.census.indicator_schemas import (
    IndicatorResult,
    IndicatorSearchResult,
)
from unitedstats.census.schemas import (
    AcsResult,
    AcsSearchResult,
    BusinessIndustry,
    BusinessMeasure,
    BusinessResult,
    Dataset,
    DatasetSearchResult,
    PopulationResult,
    RankBy,
    Report,
    ReportTable,
    SmallAreaMeasure,
    SmallAreaResult,
    TradeResult,
    VariableSearchResult,
)

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def census_get_trade(
    partners: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
    frequency: Literal["annual", "monthly"] = "annual",
) -> TradeResult:
    """Get U.S. exports, imports and the trade balance in goods with any country.

    `partners` takes country names, Census country codes, regions such as "European
    Union", "World", or "all countries" to rank partners. Data start in 1985 or
    later. Defaults to the last five years, or the last two when monthly. Goods only, on
    a Census basis: no services, so "World" is not the headline trade deficit, and no
    detail by product.
    Keywords: trade deficit, surplus, trading partner, exports to, imports from,
    Ecuador, China, Mexico, Canada, foreign trade, international trade.
    """
    return await trade.get_trade(partners, start_year, end_year, frequency)


@tool(annotations=READ_ONLY)
async def census_search_acs(
    query: str, dataset: Dataset = "1-year", year: int | None = None
) -> AcsSearchResult:
    """Find the American Community Survey (ACS) variable for a topic.

    Searches the lines of every ACS detailed table and returns IDs such as B19013_001
    for census_get_acs, closest first. Use the words Census would use: "foreign born"
    rather than "immigrants".
    Keywords: population, ancestry, Hispanic origin, income, poverty, education,
    housing, rent, language, commuting, health insurance, demographics.
    """
    return await acs.search(query, dataset, year)


@tool(annotations=READ_ONLY)
async def census_get_acs(
    variables: list[str],
    geographies: list[str] | None = None,
    years: list[int] | None = None,
    dataset: Dataset = "1-year",
) -> AcsResult:
    """Get American Community Survey (ACS) estimates with their margins of error.

    `variables` takes lines such as B19013_001 (median household income), or a table
    such as B03001 (Hispanic origin) for all its lines. `geographies` takes names as
    Census writes them ("Texas", "Los Angeles County, California"), GEO_IDs, or "all
    states", "all metro areas", "all counties in Texas" or "all places in Texas"; the default is the United States. `years` defaults to the latest.
    1-year estimates cover areas of 65,000 people or more; use 5-year for any county.
    Keywords: population, household income by state or county, Ecuadorian, Hispanic or
    Latino origin, poverty, rent, education, survey estimates.
    """
    return await acs.get_acs(
        variables, geographies or ["United States"], years, dataset
    )


@tool(annotations=READ_ONLY)
async def census_get_report_table(
    table: int = 1, row_contains: str | None = None, report: Report = "income"
) -> ReportTable:
    """Get a table of the yearly Census reports on income, poverty or health insurance.

    These are the national headline figures, from the Current Population Survey. They
    differ from the ACS, so name the survey. `row_contains` keeps the rows whose label
    contains the text or whose section is the text, such as "All households" or "ALL
    RACES".
    `report="income"`: 1 median by household type, race, age, region, education; 2 its
    history since 1967 in constant dollars; 3 income after taxes; 5 and 6 inequality
    (Gini, shares, percentiles).
    `report="poverty"`: 1 official poverty rate by age, race, region, work; 2 families;
    3 history since 1959; 4 Supplemental Poverty Measure (SPM); 5 and 6 effect of
    Social Security, tax credits, SNAP and other programs on the SPM; 7 both measures;
    8 SPM since 2009; 10 poverty line (thresholds) in dollars; 15 states, official; 17
    states, both measures, as a 3-year average. The official rate and the SPM are not
    the same: say which.
    `report="health_insurance"`: 1 people by type of coverage (private, Medicare,
    Medicaid, uninsured); 2 history since 2017 by age; 3 and 4 rates by characteristic;
    5 uninsured children and adults; 6 uninsured rate since 2013; 7 uninsured by
    Medicaid expansion.
    Keywords: median household income, real income, income inequality, Gini index,
    income by race, official poverty rate, people in poverty, child poverty, poverty
    line, poverty threshold, supplemental poverty, uninsured rate, without health
    insurance, health coverage, Medicaid coverage.
    """
    return await reports.get_report_table(table, row_contains, report)


@tool(annotations=READ_ONLY)
async def census_get_population(
    geographies: list[str] | None = None,
    years: list[int] | None = None,
    rank_by: RankBy | None = None,
    top: int | None = None,
    lowest: bool = False,
    min_population: int = 0,
    vintage: int | None = None,
) -> PopulationResult:
    """Get the official population each July 1 since 2020, and why it changed.

    Gives births, deaths, international and domestic migration for the nation,
    regions, states and counties. `geographies` takes names ("Texas", "Harris County,
    Texas"), GEO_IDs, "all states", "all counties" or "all counties in Texas"; the
    default is the United States. `years` defaults to the latest. `rank_by` orders the
    places in one year and keeps the first `top` (10); `lowest` starts from the other end,
    for the biggest losses. Census leaves counties under 20,000 people out of its
    percent rankings: use `min_population` for that. `vintage` reads the estimates as
    published in an earlier year. These are not survey estimates and have no margin
    of error.
    Keywords: how many people live in, population growth, fastest growing, losing
    population, net migration, births and deaths, components of change, population
    estimates by state or county.
    """
    return await population.get_population(
        geographies or ["United States"],
        years,
        rank_by,
        top,
        lowest,
        min_population,
        vintage,
    )


@tool(annotations=READ_ONLY)
async def census_get_small_areas(
    geographies: list[str] | None = None,
    years: list[int] | None = None,
    measures: list[SmallAreaMeasure] | None = None,
    rank_by: SmallAreaMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> SmallAreaResult:
    """Get the poverty rate and median household income of any county, year by year.

    These are Census's Small Area Income and Poverty Estimates (SAIPE), from a model.
    They cover every county for single years since 2005, and Census recommends them for
    counties. They are not the official poverty rate nor the ACS rate: name SAIPE.
    `geographies` takes names ("Harris County, Texas", "Texas"), GEO_IDs, "all states",
    "all counties" or "all counties in Texas"; the default is the United States. `years`
    defaults to the latest. `measures` defaults to the poverty rate, the people in
    poverty and median household income; there are also rates and numbers for those
    under 18, school-age children (5 to 17, in families) and, for states only, those
    under 5. `rank_by` orders the places in one year and keeps the first `top` (10);
    `lowest` starts from the other end.
    Keywords: county poverty rate, poorest county, richest county, highest poverty
    counties, child poverty by county, income by county, small area estimates, SAIPE,
    Title I school funding.
    """
    return await small_area.get_small_areas(
        geographies or ["United States"], years, measures, rank_by, top, lowest
    )


@tool(annotations=READ_ONLY)
async def census_get_county_business(
    geographies: list[str] | None = None,
    year: int | None = None,
    industry: BusinessIndustry = "all",
    rank_by: BusinessMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
    min_jobs: int | None = None,
) -> BusinessResult:
    """Rank all counties by pay, jobs or payroll, or list those of a state.

    From Census's County Business Patterns (CBP): one year of jobs, annual payroll, pay
    per job and establishments, for the whole county or one broad `industry`. It leaves
    out most government jobs and the self-employed. `geographies` takes "all counties"
    (the default), "all counties in Texas", names ("Harris County, Texas") or GEO_IDs.
    `year` defaults to the latest. `rank_by` orders the counties and keeps the first
    `top` (10); `lowest` starts from the other end. A ranking by pay_per_job keeps
    counties with `min_jobs` (10,000, or 1,000 in one industry). For newer figures of a
    county by name, use bls_get_series.
    Keywords: highest paying counties, which county has the most jobs, average pay by
    county, county employment ranking, factory jobs by county, businesses by county.
    """
    return await county_business.get_county_business(
        geographies, year, industry, rank_by, top, lowest, min_jobs
    )


@tool(annotations=READ_ONLY)
async def census_search_indicators(query: str = "") -> IndicatorSearchResult:
    """Find a Census indicator on retail sales, construction or homeownership.

    Covers five programs: advance and monthly retail sales by kind of store, new
    residential construction (housing starts, building permits, completions) by region,
    construction spending by type, and homeownership and vacancy rates by region. An
    empty query lists the headline series.
    Keywords: retail trade, store inventories, home building, vacant homes.
    """
    return await economic.search(query)


@tool(annotations=READ_ONLY)
async def census_get_indicators(
    indicators: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
) -> IndicatorResult:
    """Get retail sales, housing starts, construction spending or homeownership.

    Returns monthly or quarterly national figures from the Census Bureau, newest first,
    with a citation. Defaults to the last three calendar years. Names come from
    census_search_indicators: MARTS/44X72/SM/US/SA (retail sales),
    RESCONST/ASTARTS/TOTAL/US/SA (housing starts), RESCONST/APERMITS/TOTAL/US/SA
    (building permits), VIP/AXXXX/T/US/SA (construction spending), HV/RATE/HOR/US/NSA
    (homeownership rate). SA is seasonally adjusted and NSA is not.
    Keywords: store sales, online sales, restaurant sales, new homes built, building
    permits, homeowners, rental vacancy rate, home ownership.
    """
    return await economic.get_indicators(indicators, start_year, end_year)


@tool(annotations=READ_ONLY)
async def census_search_datasets(
    query: str, year: int | None = None
) -> DatasetSearchResult:
    """Find which Census Bureau survey or dataset covers a topic, and its years.

    Searches every dataset of the Census data API: the decennial census, ACS, Current
    Population Survey and its supplements (voting, food security, school enrollment),
    economic census, county business patterns, trade by product, housing, business
    formation and more. Then use census_search_variables with the dataset it names.
    Keywords: which survey asks about, Census data source, what data exist, survey
    catalogue, business patterns, voting supplement, economic census.
    """
    return await variables.search_datasets(query, year)


@tool(annotations=READ_ONLY)
async def census_search_variables(
    query: str, dataset: str, year: int | None = None
) -> VariableSearchResult:
    """Find a variable in any Census dataset: what it measures and its answer codes.

    `dataset` comes from census_search_datasets, such as "cps/asec/mar" or
    "acs/acs1/subject". `query` takes a topic or a variable's exact name. `year`
    defaults to the latest. It returns definitions, not figures. For the ACS tables
    that census_get_acs reads, use census_search_acs.
    Keywords: variable, codebook, data dictionary, question wording, answer codes,
    survey weight, microdata, what does this variable mean.
    """
    return await variables.search_variables(query, dataset, year)
