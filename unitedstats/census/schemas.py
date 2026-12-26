from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance

Dataset = Literal["1-year", "5-year"]
Report = Literal["income", "poverty", "health_insurance"]
RankBy = Literal[
    "population",
    "change",
    "percent_change",
    "births",
    "deaths",
    "natural_change",
    "international_migration",
    "domestic_migration",
    "net_migration",
]

SmallAreaMeasure = Literal[
    "poverty_rate",
    "people_in_poverty",
    "child_poverty_rate",
    "children_in_poverty",
    "school_age_poverty_rate",
    "school_age_in_poverty",
    "under_5_poverty_rate",
    "under_5_in_poverty",
    "median_household_income",
]

BusinessMeasure = Literal["jobs", "annual_payroll", "pay_per_job", "establishments"]
BusinessIndustry = Literal[
    "all",
    "agriculture support and forestry",
    "mining, oil and gas",
    "utilities",
    "construction",
    "manufacturing",
    "wholesale trade",
    "retail trade",
    "transportation and warehousing",
    "information",
    "finance and insurance",
    "real estate",
    "professional, scientific and technical services",
    "management of companies",
    "administrative and waste services",
    "private education",
    "health care and social assistance",
    "arts, entertainment and recreation",
    "accommodation and food services",
    "other services",
]


class TradeObservation(BaseModel):
    period: str = Field(description="'2025' or '2025-10'.")
    exports: float = Field(description="U.S. exports to the partner.")
    imports: float = Field(description="U.S. imports from the partner.")
    balance: float = Field(
        description="Exports minus imports, computed here. Negative is a U.S. deficit."
    )
    months: str | None = Field(
        default=None, description="Set when the year is incomplete: what it covers."
    )


class PartnerTrade(BaseModel):
    code: str = Field(description="Census country code.")
    name: str
    observations: list[TradeObservation] = Field(description="Newest first.")
    citation: str


class TradeResult(BaseModel):
    units: str
    partners: list[PartnerTrade]
    warnings: list[str]
    provenance: Provenance


class AcsLine(BaseModel):
    variable: str = Field(description="Pass this to census_get_acs.")
    label: str = Field(description="The line, with the headings above it.")
    title: str = Field(description="Title of the table.")
    universe: str = Field(description="Who or what the table counts.")


class AcsSearchResult(BaseModel):
    dataset: Dataset
    year: int
    matches: list[AcsLine]
    total_matches: int
    provenance: Provenance


class AcsObservation(BaseModel):
    variable: str
    geography: str
    geo_id: str
    period: str = Field(description="'2025', or '2020-2024' for 5-year estimates.")
    estimate: float | None
    margin_of_error: float | None = Field(
        description="At the 90 percent confidence level."
    )
    note: str | None = Field(
        default=None, description="Why a value is missing or needs care."
    )


class AcsResult(BaseModel):
    dataset: Dataset
    variables: list[AcsLine]
    observations: list[AcsObservation] = Field(description="Newest first.")
    citations: list[str]
    warnings: list[str]
    provenance: list[Provenance] = Field(description="One for each data file.")


class ReportRow(BaseModel):
    section: str | None = Field(description="The heading the row sits under.")
    label: str
    values: list[float | None] = Field(description="In the order of `columns`.")
    significant: list[str] = Field(
        description="Columns where Census prints an asterisk: the change is "
        "statistically different from zero at the 90 percent level."
    )
    footnotes: list[str] = Field(description="Markers explained in `notes`.")


class ReportTable(BaseModel):
    report: Report
    table: int
    title: str
    measure: str | None = Field(
        description="Which poverty or insurance measure this is. Name it in the answer."
    )
    basis: str = Field(description="The units, dollars and other conditions.")
    columns: list[str]
    rows: list[ReportRow]
    total_rows: int = Field(description="Rows that matched, before any cut.")
    notes: list[str]
    warnings: list[str]
    citation: str
    provenance: Provenance


class PopulationObservation(BaseModel):
    year: int = Field(description="The population is the one on July 1 of this year.")
    population: int | None
    changes_since: str = Field(
        description="Every change below runs from this date to July 1 of `year`."
    )
    change: int | None
    percent_change: float | None = Field(
        description="Computed here. Empty for 2020, which is not a full year."
    )
    births: int | None
    deaths: int | None
    natural_change: int | None = Field(description="Births minus deaths.")
    international_migration: int | None = Field(description="Net, from abroad.")
    domestic_migration: int | None = Field(
        description="Net, from the rest of the country. Zero for the nation."
    )
    net_migration: int | None = Field(description="International plus domestic.")
    residual: int | None = Field(
        description="Change that Census cannot assign to births, deaths or migration."
    )


class PopulationPlace(BaseModel):
    geo_id: str
    geography: str
    base_2020: int | None = Field(
        description="Census's estimates base for April 1, 2020. It is not the count of "
        "the 2020 Census."
    )
    observations: list[PopulationObservation] = Field(description="Newest first.")


class PopulationResult(BaseModel):
    vintage: int = Field(description="The yearly release all the figures come from.")
    places: list[PopulationPlace] = Field(description="In rank order if ranked.")
    total_places: int = Field(description="Places that matched, before `top`.")
    warnings: list[str]
    citations: list[str]
    provenance: list[Provenance] = Field(description="One for each file.")


class SmallAreaEstimate(BaseModel):
    year: int
    measure: SmallAreaMeasure
    estimate: float | None = Field(description="Empty where Census publishes none.")
    low: float | None = Field(
        description="Lower end of the 90 percent confidence interval."
    )
    high: float | None = Field(description="Upper end of the same interval.")


class SmallAreaPlace(BaseModel):
    geo_id: str
    geography: str
    estimates: list[SmallAreaEstimate] = Field(description="Newest first.")


class SmallAreaResult(BaseModel):
    source: str = Field(description="Name it beside each figure.")
    units: dict[str, str] = Field(description="What each measure counts, and its unit.")
    places: list[SmallAreaPlace] = Field(description="In rank order if ranked.")
    total_places: int = Field(description="Places that matched, before `top`.")
    warnings: list[str]
    citations: list[str]
    provenance: list[Provenance] = Field(description="One for each year.")


class BusinessPlace(BaseModel):
    geo_id: str
    geography: str
    jobs: int | None = Field(default=None, description="Empty if Census withholds it.")
    annual_payroll: int | None = None
    pay_per_job: int | None = None
    establishments: int | None = None
    jobs_noise: str | None = Field(
        default=None, description="G, H or J: see the warnings."
    )
    payroll_noise: str | None = None


class BusinessResult(BaseModel):
    source: str
    year: int
    industry: BusinessIndustry
    units: dict[BusinessMeasure, str]
    places: list[BusinessPlace] = Field(description="In rank order if ranked.")
    total_places: int = Field(description="Counties that matched, before `top`.")
    warnings: list[str]
    citation: str
    provenance: Provenance


class DatasetMatch(BaseModel):
    dataset: str = Field(description="Pass it to census_search_variables.")
    title: str
    description: str
    years: list[int] = Field(description="Empty for a time series.")
    microdata: bool = Field(
        description="Whether it has one record per person or household, not totals."
    )


class DatasetSearchResult(BaseModel):
    query: str
    matches: list[DatasetMatch] = Field(description="Closest first.")
    provenance: Provenance


class VariableMatch(BaseModel):
    name: str
    label: str = Field(description="What it measures, with the headings above it.")
    concept: str | None = Field(description="The table or subject it belongs to.")
    group: str | None = Field(description="Table ID.")
    weight: str | None = Field(description="The survey weight Census suggests.")
    codes: dict[str, str] | None = Field(description="What each answer code means.")
    codes_left_out: int


class VariableSearchResult(BaseModel):
    dataset: str
    title: str
    year: int | None
    matches: list[VariableMatch] = Field(description="Closest first.")
    api_url: str
    citation: str
    warnings: list[str]
    provenance: Provenance
