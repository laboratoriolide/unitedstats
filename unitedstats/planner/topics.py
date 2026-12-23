"""Curated map from everyday words to the calls that answer them.

A term matches whole words, singular or plural. tests/test_planner.py checks that
every tool named here exists and that every BLS series ID is in the curated list.
When a question is about states, `state_steps` replace `steps`, and the planner adds
the states it names to their arguments.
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
    state_steps: tuple[PlanStep, ...] = ()


class Gap(NamedTuple):
    label: str
    terms: tuple[str, ...]
    agency: str
    url: str


def _series(purpose: str, *series_ids: str) -> PlanStep:
    return PlanStep("bls_get_series", purpose, {"series_ids": list(series_ids)})


def _table(purpose: str, table: str, *lines: int, **options: Any) -> PlanStep:
    return PlanStep(
        "bea_get_table", purpose, {"table": table, "lines": list(lines), **options}
    )


def _states(purpose: str, table: str, line: int, **options: Any) -> PlanStep:
    return PlanStep(
        "bea_get_state_data", purpose, {"table": table, "line": line, **options}
    )


PRICE_LEVELS = _states("Price level of each state (US = 100)", "SARPP", 1)
REAL_INCOME = _states(
    "Personal income adjusted for prices, with its change over the year",
    "SARPI",
    1,
    percent_change=True,
)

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
        "GDP and economic growth",
        (
            "gdp",
            "gross domestic product",
            "economic growth",
            "economy grow",
            "economy grew",
            "economic output",
            "size of the economy",
            "recession",
        ),
        (
            _table("Real GDP growth, percent at an annual rate", "T10101", 1),
            _table("GDP in current dollars", "T10105", 1),
            _table(
                "Real GDP in chained dollars, to compute growth over the quarter",
                "T10106",
                1,
            ),
        ),
        (
            (
                "The growth figures in table 1.1.1 are annual rates. Growth over the "
                "quarter itself is about a quarter of that: compute it from table 1.1.6 "
                "and say it is computed."
            ),
            (
                "BEA publishes three estimates of each quarter, about a month apart, and "
                "revises again every September. These tools give the current figure only. "
                "Do not repeat an earlier estimate as if it still stood."
            ),
            "Quarterly GDP in dollars is at an annual rate. Do not add quarters up.",
        ),
        (
            _states(
                "Real GDP growth by state, quarterly, percent at an annual rate",
                "SQGDP11",
                1,
            ),
            _states("Real GDP growth by state, annual, percent", "SAGDP11", 1),
            _states("GDP by state in current dollars, annual", "SAGDP2", 1),
        ),
    ),
    Topic(
        "Consumer spending and PCE inflation",
        (
            "pce",
            "pce inflation",
            "pce price",
            "core pce",
            "consumer spending",
            "personal consumption",
            "household spending",
        ),
        (
            _table(
                "PCE inflation: all items (line 1) and without food and energy (line "
                "25), percent at an annual rate",
                "T20307",
                1,
                25,
            ),
            _table(
                "The monthly PCE price index, all items (line 1) and core (line 25), "
                "with enough months for a 12-month change",
                "T20804",
                1,
                25,
                frequency="M",
                last_n=13,
            ),
            _table(
                "Growth in real consumer spending, percent at an annual rate",
                "T10101",
                2,
            ),
            _table("Consumer spending in current dollars", "T10105", 2),
        ),
        (
            (
                "The PCE price index is BEA's and the CPI is the BLS's. They give "
                "different inflation rates, so name the one you use."
            ),
            (
                "Table 2.8.4 holds index levels. Compute the 12-month change from the "
                "newest month and the same month a year before, and say it is computed."
            ),
        ),
        (
            _states("Consumer spending by state, current dollars", "SAPCE1", 1),
            _states("Consumer spending per person by state, dollars", "SAPCE2", 1),
        ),
    ),
    Topic(
        "Personal income and saving",
        (
            "personal income",
            "disposable income",
            "per capita income",
            "income per capita",
            "income per person",
            "saving rate",
            "savings rate",
            "personal saving",
        ),
        (
            _table(
                "Personal income (line 1), disposable income (27) and the saving rate "
                "(35)",
                "T20100",
                1,
                27,
                35,
            ),
        ),
        (
            (
                "Personal income is BEA's total for all residents. It is not median "
                "household income, which the Census Bureau publishes."
            ),
            (
                "Say whether an income figure is adjusted for prices. The two can move in "
                "opposite directions."
            ),
        ),
        (
            REAL_INCOME,
            _states(
                "Personal income in current dollars, not adjusted for prices, with its "
                "change over the year",
                "SAINC1",
                1,
                percent_change=True,
            ),
            _states("Personal income per person, current dollars", "SAINC1", 3),
        ),
    ),
    Topic(
        "Price levels by state",
        (
            "price level",
            "price parity",
            "price parities",
            "cost of living",
            "most expensive",
            "cheapest",
        ),
        (PRICE_LEVELS,),
        (
            (
                "A price parity compares places within one year. Its change between years "
                "is not inflation."
            ),
            "The ranking includes the District of Columbia, which is not a state.",
        ),
        (PRICE_LEVELS,),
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
        "Minimum wage (the wage series here are averages, not the legal minimum)",
        ("minimum wage",),
        "Department of Labor",
        "https://www.dol.gov/agencies/whd/minimum-wage",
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
