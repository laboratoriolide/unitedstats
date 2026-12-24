"""Curated map from everyday words to the calls that answer them.

A term matches whole words, singular or plural. tests/test_planner.py checks that
every tool named here exists and that every series ID is in the curated list.
"""

from typing import Any, NamedTuple


class PlanStep(NamedTuple):
    tool: str
    purpose: str
    arguments: dict[str, Any]


class Topic(NamedTuple):
    label: str
    terms: tuple[str, ...]
    steps: tuple[PlanStep, ...]
    caveats: tuple[str, ...] = ()


class Gap(NamedTuple):
    label: str
    terms: tuple[str, ...]
    agency: str
    url: str


def _series(purpose: str, *series_ids: str) -> PlanStep:
    return PlanStep("bls_get_series", purpose, {"series_ids": list(series_ids)})


TOPICS = (
    Topic(
        "Consumer prices and inflation",
        ("inflation", "cpi", "consumer price", "cost of living", "price index"),
        (
            _series(
                "The all-items index, adjusted (CUSR0000SA0) and not adjusted "
                "(CUUR0000SA0) for season",
                "CUSR0000SA0",
                "CUUR0000SA0",
            ),
            _series("The index without food and energy (core)", "CUSR0000SA0L1E"),
        ),
        (
            (
                "These are index levels, not rates. Compute a one-month change from "
                "CUSR0000SA0 and a 12-month change from CUUR0000SA0, as BLS does in its "
                "headlines, and say it is computed."
            ),
            # bls.gov/cpi/notices/2026/12m-changes-202610.htm, read 2026-12-22.
            (
                "BLS collected no prices in October 2025, so most October 2025 indexes "
                "and the October 2026 12-month changes that need them do not exist. Say "
                "so instead of estimating them."
            ),
        ),
    ),
    Topic(
        "Producer prices",
        ("producer price", "ppi", "wholesale price"),
        (_series("The final-demand index", "WPSFD4"),),
        ("This is an index level, not a rate.",),
    ),
    Topic(
        "Unemployment and participation",
        (
            "unemployment",
            "unemployed",
            "jobless",
            "labor force",
            "labour force",
            "participation rate",
        ),
        (
            _series(
                "The unemployment rate, adjusted (LNS14000000) and not adjusted "
                "(LNU04000000) for season",
                "LNS14000000",
                "LNU04000000",
            ),
            _series(
                "The labor force participation rate and the employment-population ratio",
                "LNS11300000",
                "LNS12300000",
            ),
        ),
        ("Say whether a rate is seasonally adjusted: the two versions differ.",),
    ),
    Topic(
        "Payroll jobs",
        (
            "payroll",
            "nonfarm",
            "employment",
            "jobs added",
            "add jobs",
            "job growth",
            "job",
            "hiring",
        ),
        (_series("Total nonfarm employment, in thousands", "CES0000000001"),),
        (
            (
                "The series is a level. Jobs added in a month is that month minus the one "
                "before."
            ),
            (
                "BLS revises recent months. Give the current figure, and do not repeat one "
                "from an earlier release as if it still stood."
            ),
        ),
    ),
    Topic(
        "Wages and hours",
        ("wage", "earnings", "hourly pay", "pay", "salary", "salaries", "hours worked"),
        (
            _series(
                "Average hourly earnings and weekly hours, private sector",
                "CES0500000003",
                "CES0500000002",
            ),
            _series(
                "The Employment Cost Index, which holds the mix of jobs fixed",
                "CIS1010000000000I",
            ),
        ),
        ("These are in current dollars, not adjusted for inflation.",),
    ),
    Topic(
        "Job openings and quits",
        ("job opening", "jolts", "vacancy", "vacancies", "quit", "resignation"),
        (
            _series(
                "Job openings and quits",
                "JTS000000000000000JOL",
                "JTS000000000000000QUL",
            ),
        ),
    ),
    Topic(
        "Productivity",
        ("productivity", "output per hour"),
        (_series("Nonfarm business labor productivity", "PRS85006092"),),
        ("The values are percent changes from the previous quarter, not levels.",),
    ),
    Topic(
        "Births and fertility",
        (
            "birth",
            "birth rate",
            "born",
            "fertility",
            "teen birth",
            "teen pregnancy",
            "preterm",
            "premature",
            "cesarean",
            "c-section",
            "low birthweight",
        ),
        (
            PlanStep(
                "cdc_get_birth_rates",
                "The general fertility rate by month, for the nation. `topics` has "
                "rates by age of mother, preterm births and others",
                {},
            ),
            PlanStep(
                "cdc_get_birth_death_counts",
                "Number of births by month. `states` takes full state names",
                {"measure": "births"},
            ),
        ),
        (
            (
                "The counts stop well before the rates do. Say which month a count is "
                "for, and do not present it as current."
            ),
            "These are provisional figures. Say so.",
        ),
    ),
    Topic(
        "Deaths and causes of death",
        (
            "death",
            "death rate",
            "die",
            "died",
            "mortality",
            "cause of death",
            "causes of death",
            "heart disease",
            "cancer",
            "covid",
            "overdose",
            "drug overdose",
            "suicide",
            "homicide",
            "gun death",
        ),
        (
            PlanStep(
                "cdc_get_deaths",
                "Number of deaths by month, all causes. `states` takes full state "
                "names, and `frequency` can be 'year'",
                {},
            ),
            PlanStep(
                "cdc_get_death_rates",
                "National death rates by month. Name the causes in `causes`",
                {},
            ),
            PlanStep(
                "cdc_get_state_death_rates",
                "Death rates for every state. Name the causes in `causes`",
                {},
            ),
            PlanStep(
                "cdc_get_leading_causes",
                "Final deaths for the ten leading causes, 1999 to 2017",
                {},
            ),
        ),
        (
            "All but the 1999 to 2017 figures are provisional. Say so.",
            (
                "Compare places and years with the rates adjusted for age, not with the "
                "number of deaths."
            ),
            "Do not add causes: some deaths are counted under two of them.",
        ),
    ),
    Topic(
        "Infant and maternal mortality",
        (
            "infant mortality",
            "infant death",
            "baby death",
            "neonatal",
            "sids",
            "maternal mortality",
            "maternal death",
        ),
        (
            PlanStep(
                "cdc_get_infant_maternal_mortality",
                "Infant mortality by month, for the nation",
                {"kind": "infant"},
            ),
            PlanStep(
                "cdc_get_infant_maternal_mortality",
                "Maternal mortality by month, for the nation",
                {"kind": "maternal"},
            ),
        ),
        ("These are provisional figures. Say so.",),
    ),
    Topic(
        "Revisions and past versions of a figure",
        (
            "revision",
            "revised",
            "vintage",
            "originally reported",
            "originally published",
            "first reported",
            "first published",
            "previously reported",
        ),
        (
            PlanStep(
                "us_list_archive",
                "The files kept with their past versions. Then call us_get_vintage",
                {},
            ),
        ),
        (
            (
                "The archive only goes back to its first copy. For an earlier date, "
                "say so instead of giving the current figure."
            ),
        ),
    ),
)

NOT_COVERED = (
    Gap(
        "Life expectancy",
        ("life expectancy",),
        "National Center for Health Statistics (CDC)",
        "https://www.cdc.gov/nchs/",
    ),
    Gap(
        "Minimum wage (the wage series here are averages, not the legal minimum)",
        ("minimum wage",),
        "Department of Labor",
        "https://www.dol.gov/agencies/whd/minimum-wage",
    ),
    Gap(
        "GDP and national accounts",
        (
            "gdp",
            "gross domestic product",
            "economic growth",
            "pce",
            "consumer spending",
        ),
        "Bureau of Economic Analysis",
        "https://www.bea.gov/",
    ),
    Gap(
        "Personal income and price levels by state",
        ("personal income", "price level", "price parity", "price parities"),
        "Bureau of Economic Analysis",
        "https://www.bea.gov/",
    ),
    Gap(
        "Household income and poverty",
        ("household income", "median income", "family income", "poverty"),
        "Census Bureau",
        "https://www.census.gov/",
    ),
    Gap(
        "Population and its characteristics",
        ("population", "demographic", "ancestry", "immigrant", "foreign-born"),
        "Census Bureau",
        "https://www.census.gov/",
    ),
    Gap(
        "Trade in goods",
        ("trade", "export", "import", "tariff"),
        "Census Bureau",
        "https://www.census.gov/foreign-trade/",
    ),
    Gap(
        "Interest rates",
        ("interest rate", "federal funds", "fed rate", "mortgage rate"),
        "Federal Reserve Board",
        "https://www.federalreserve.gov/",
    ),
)

STATES = tuple(
    """Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|
    Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|
    Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|
    New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|
    Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|
    Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|
    District of Columbia|Puerto Rico""".replace("\n    ", "").split("|")
)
