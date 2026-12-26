import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, Field, field_validator

from unitedstats.answer_check.periods import PATTERN, is_real
from unitedstats.core.models import Provenance

NUMBER = re.compile(r"[+-]?(\d+|\d{1,3}(,\d{3})+)?(\.\d+)?")

Measure = Literal[
    "level",
    "change",
    "percent_change",
    "change_12_months",
    "percent_change_12_months",
]
Check = Literal[
    "value",
    "scale",
    "unit",
    "seasonal_adjustment",
    "geography",
    "margin_of_error",
    "period",
    "newer_period",
    "not_published",
    "series",
    "calculation",
]


def clean_number(text: str) -> str:
    """'$1,234.50' -> '1234.50'. A typeset minus and (1.2) both mean negative."""
    text = re.sub(r"[\s$%]", "", text).replace("\N{MINUS SIGN}", "-")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    if not NUMBER.fullmatch(text) or not re.search(r"\d", text):
        raise ValueError("Pass the number as the answer writes it, such as '4.0'.")
    return text.replace(",", "")


SERIES_IDS = (
    "bls: the BLS ID, such as LNS14000000. "
    "census: 'acs1/B19013_001/Texas' (1-year ACS) or 'acs5/...' (5-year); "
    "'trade/balance/Ecuador' (or exports, imports); 'population/population/Texas' (or "
    "change, percent_change, births, deaths, natural_change, international_migration, "
    "domestic_migration, net_migration); 'report/1/Median income/All households' "
    "(table, column, row or section of the income report); the same for "
    "'poverty/1/Below poverty | Percent/Total' and 'health-insurance/6/All persons/"
    "All Persons'; "
    "'saipe/poverty_rate/Harris County, Texas' (or another measure of "
    "census_get_small_areas); "
    "'cbp/all/pay_per_job/Harris County, Texas': an industry and a measure of "
    "census_get_county_business; "
    "'indicator/MARTS/44X72/SM/US/SA', the name census_get_indicators uses. "
    "nyfed: 'SOFR', 'EFFR' or another rate; 'EFFR/target_low', 'EFFR/target_high'. "
    "treasury: 'debt/total' (or held_by_public, intragovernmental); 'budget/deficit' "
    "(or receipts, outlays); 'breakdown/outlays/Net Interest'; 'rates/Treasury Bills'; "
    "'interest/total' (or public_issues, government_accounts). "
    "fhfa: 'purchase-only/TX', index and place; add -nsa to the index if it is not "
    "seasonally adjusted. "
    "frb: the series name, such as IP.B50001.S or RIFLGFCY10_N.B. "
    "noaa: 'average_temperature/month/Texas' (measure, span and place of "
    "noaa_get_climate); add -departure or -percent_of_normal to the measure. "
    "usdm: 'area_percent/D1/Texas' for D1 or worse, 'area_percent/D1-only/Texas' for "
    "D1 alone (or people, people_percent), by the date of the map. "
    "epa: 'aqi/days_over_100/Houston, TX' or 'aqi/median_aqi/Harris County, Texas', by "
    "year, with a measure of epa_get_air_quality. "
    "cdc: 'deaths/Texas'; 'death-rate/Suicide'; 'birth-rate/Teen Birth Rates/15-19 "
    "years'; 'infant-mortality/Infant mortality'; 'state-death-rate/Suicide/Texas'; "
    "'births/Texas'; 'final-deaths/Cancer/Texas'; 'life-expectancy/Texas' (add /Male "
    "or /Female); "
    "'health/obesity/Texas' and 'county-health/obesity/Harris County, Texas' (or another "
    "measure of cdc_get_state_health or cdc_get_county_health; health-age-adjusted and "
    "county-health-age-adjusted for those rates). "
    "cms: 'medicare/beneficiaries/Texas' (or another measure of "
    "cms_get_medicare_enrollment, and a county as 'Harris County, Texas'), by month or "
    "year; 'medicaid-updated/total/Texas' or 'medicaid-preliminary/total/Texas', by the "
    "`report` of the row (or medicaid, chip, children, adults). "
    "dhs: 'permanent_residents/Ecuador', 'naturalizations/Ecuador', "
    "'green-card-class/Refugees and asylees/Ecuador', 'encounters/southwest/Ecuador' "
    "(border all, southwest, northern or other), 'refugee_arrivals/Syria', "
    "'asylum_grants/Venezuela' (or affirmative_asylum, defensive_asylum), "
    "'removals/Mexico' (or enforcement_returns, administrative_returns, "
    "title_42_expulsions, all_repatriations; Total for everyone). "
    "fema: 'total_assistance/Texas', 'declarations/Texas/Hurricane', by year declared; "
    "'disaster/4827/public_assistance'. "
    "fdic: 'industry/net_income/United States', 'bank/628/assets' (certificate), "
    "'failures/count/United States', 'deposits/Miami-Dade, Florida'; "
    "'commercial/institutions/United States' for yearly commercial bank totals. "
    "ncua: 'assets/Texas' (or credit_unions, members, shares_and_deposits, loans, "
    "net_income_year_to_date, net_income_annual_rate), or 'assets/5536' for the credit "
    "union with that charter number, by quarter. "
    "irs: 'income/wages/amount/Texas'; 'migration/net_people/Texas', or "
    "'.../Texas/California' for one other state, with periods like 2023-2024. "
    "usaspending: 'contracts/agency/NASA', 'total/country/Ecuador', "
    "'grants/recipient-state/Texas', 'total/all'. Its quarters are calendar ones. "
    "ers: 'food/consumer/Eggs' (yearly percent change, or its forecast midpoint; or "
    "food/producer), 'farm/FIANTFI--P/Texas', 'security/food_insecure/Texas' (or "
    "very_low). Its figures are levels, even the percent changes. "
    "phillyfed: 'payrolls/2026-11', payroll jobs as the report published that month gave "
    "them, before later revisions; 'gdp-growth/2026-11', growth of real GDP at an annual "
    "rate as it stood in the middle of that month, as a level. "
    "fna: 'snap/persons/Texas' (or households, benefits, benefit_per_person, "
    "benefit_per_household), by month or fiscal year; 'snap-costs/total_costs' (or "
    "benefits, other_costs). "
    "bts: the series of bts_get_transport, such as 'traffic_deaths' (by quarter) or "
    "'gasoline_price'; 'air_passengers-adjusted' if seasonally adjusted. "
    "hmda: 'denial_rate/Texas' (or applications, originated, originated_amount, denied, "
    "withdrawn, incomplete), by year; 'denial_rate/race/Asian/Texas' for one group of "
    "loan_purpose, loan_type, race, ethnicity or sex. "
    "nces: 'scores/reading/4/average_score/Texas' (or below_basic, at_or_above_basic, "
    "at_or_above_proficient, advanced); for a change, "
    "'change/reading/4/average_score/2019/Texas' has the first year, and `period` the "
    "last. "
    "bjs: 'redesigned/rate/Robbery' (or number) for 2024 and 2025 in the report for "
    "2025; 'victimization/rate/Robbery' (or number, percent_reported) for the reports up "
    "to 2024; 'violent-crime/all' (or reported) since 1993; 'victimization-by/age/Total "
    "violent crime/18-24'. "
)


class Calculation(BaseModel):
    """The call of a calc_ tool that gave a figure."""

    tool: Literal["calc_real_values", "calc_per_person", "calc_acs_total"]
    arguments: dict[str, Any] = Field(
        description="The arguments the tool was called with."
    )


class CitedFigure(BaseModel):
    """One figure the answer reports, and the series it comes from."""

    value: str | int | float | None = Field(
        description="The number as the answer writes it, as text to keep its zeros: "
        "'4.0', '159.5', '-0.1' for a fall of 0.1. It is matched at the precision "
        "written. Null if the answer says the figure is not published."
    )
    period: str = Field(
        pattern=PATTERN,
        description="Reference period: '2026-11', '2026-Q3', '2026-H1', '2026', "
        "'2026-11-30' for a day, 'FY2026' for a federal fiscal year, '2020-2024' for "
        "a 5-year ACS estimate, or '2023-2024' for IRS migration.",
    )
    series_id: str | None = Field(
        default=None, description="Which series, written by source. " + SERIES_IDS
    )
    source: str = Field(
        default="bls",
        description="The agency: 'bls', 'census', 'nyfed', 'treasury', 'fhfa', 'frb', "
        "'cdc', 'dhs', 'fema', 'fdic', 'irs', 'usaspending', 'noaa', 'ers', "
        "'phillyfed', 'fna', 'bts', 'usdm', 'hmda', 'epa', 'ncua', 'nces', 'cms' or "
        "'bjs'.",
    )
    unit: str | None = Field(
        default=None,
        description="As written: 'percent', 'jobs', 'million jobs', 'dollars'. A "
        "scale word (thousand, million, billion, trillion) multiplies the value. The "
        "change of a rate in percent is in 'percentage points'.",
    )
    measure: Measure | None = Field(
        default=None,
        description="What the figure says about the series: its level, or its change "
        "from the period before or from 12 months before, in units or in percent. "
        "Inflation is percent_change_12_months; jobs added in a month is change.",
    )
    seasonally_adjusted: bool | None = Field(
        default=None, description="What the answer says; null if it does not say."
    )
    geography: str | None = Field(
        default=None,
        description="The place the figure is for, such as 'Texas', "
        "'Harris County, Texas' or 'United States'.",
    )
    margin_of_error: str | int | float | None = Field(
        default=None,
        description="As written next to the value, in the same unit, without the ±.",
    )
    calculation: Calculation | None = Field(
        default=None,
        description="Only for the result of a calc_ tool: a real value, an amount per "
        "person, or a sum or share of ACS estimates. The tool runs again, so leave out "
        "series_id and source. For a change, `period` is the last one.",
    )

    @field_validator("period")
    @classmethod
    def _real(cls, period: str) -> str:
        if not is_real(period):
            raise ValueError(f"{period} is not a real date.")
        return period

    @field_validator("value", "margin_of_error")
    @classmethod
    def _readable(cls, value: str | float | None) -> str | float | None:
        if value is not None:
            clean_number(str(value))
        return value


class Problem(BaseModel):
    figure: int = Field(description="Position in `figures`, from 0.")
    check: Check
    problem: str
    fix: str


class Note(BaseModel):
    figure: int = Field(description="Position in `figures`, from 0.")
    note: str


class AnswerCheck(BaseModel):
    problems: list[Problem] = Field(description="What to correct before answering.")
    confirmed: list[int] = Field(
        description="Positions of the figures that agree with the source."
    )
    matched: list[Note] = Field(
        description="The series each confirmed figure agrees with. Check that it is "
        "the one the question asks about."
    )
    not_checked: list[Note] = Field(
        description="Figures this server could not re-read. They are not confirmed."
    )
    notes: list[Note] = Field(description="What the answer should also say.")
    provenance: list[Provenance]


class ReadObservation(NamedTuple):
    value: float | None
    preliminary: bool = False
    footnotes: tuple[str, ...] = ()
    margin_of_error: float | None = None
    forecast: bool = False  # the agency's forecast, not a figure for the past
    # What it covers when the period is not over, such as "January to October".
    partial: str | None = None
    # The agency's own figure can be this one, when ours is computed from rounded data
    # and falls next to a rounding boundary.
    or_rounded: float | None = None


class ReadSeries(NamedTuple):
    """A series as an agency's reader hands it over. None means not known."""

    observations: dict[str, ReadObservation]  # by period, written as in CitedFigure
    units: str | None = None
    seasonally_adjusted: bool | None = None
    adjusted_twin: str | None = None  # the adjusted version of an unadjusted series
    place: str | None = None  # "United States", or the place's name
    # The other country or countries' group in the figure, by each name it goes by.
    partners: tuple[str, ...] = ()
    # The series in words, if its ID does not say it. `described` is False when this
    # server does not know what the series measures.
    title: str | None = None
    described: bool = True
    # How a year without its own figure comes from its months or quarters. "unknown":
    # the agency may have a yearly figure, and this server cannot compute it.
    yearly: Literal["average", "sum", "unknown"] | None = None
    # Whether each period has its own sample, so a change can be tested.
    separate_samples: bool = False
    # The confidence level of its margins of error, in percent.
    margin_level: int = 90
    # What the answer must say about the measure, when others have a similar name.
    note: str | None = None
    # Only for past versions: the report the figures are from, such as "2026-11", and the
    # report that first had each period cited.
    release: str | None = None
    first_releases: dict[str, str] | None = None


class Wanted(NamedTuple):
    periods: set[str]  # the ones cited
    changes: bool  # whether the periods they are compared with are needed too


class Reading(NamedTuple):
    # Each by the ID asked for. An ID is in one of the three.
    series: dict[str, ReadSeries]
    provenance: list[Provenance]
    errors: dict[str, str]  # what is wrong with the ID
    unavailable: dict[str, str]  # why the source could not be read


# Series IDs with their periods -> what the agency publishes now, newest included.
Reader = Callable[[dict[str, Wanted]], Awaitable[Reading]]
