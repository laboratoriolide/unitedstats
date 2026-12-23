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
        "National debt",
        (
            "national debt",
            "federal debt",
            "public debt",
            "government debt",
            "us debt",
            "treasury debt",
            "debt limit",
            "debt ceiling",
            "debt held by the public",
            "government owe",
        ),
        (
            PlanStep("treasury_get_debt", "The newest daily figures", {}),
            PlanStep(
                "treasury_get_debt",
                "The total at the end of each fiscal year. `start` and `end` reach "
                "back to 1789",
                {"frequency": "fiscal_year"},
            ),
        ),
        (
            (
                "Say which debt it is. The total includes what the government owes its "
                "own trust funds; debt held by the public does not."
            ),
            (
                "The debt limit applies to a slightly different amount, which these "
                "tools do not have."
            ),
        ),
    ),
    Topic(
        "Federal budget: receipts, spending and the deficit",
        (
            "deficit",
            "budget surplus",
            "federal budget",
            "federal spending",
            "government spending",
            "government spend",
            "federal outlay",
            "federal revenue",
            "government revenue",
            "tax revenue",
            "tariff revenue",
            "customs duty",
            "customs duties",
            "income tax",
            "corporate tax",
        ),
        (
            PlanStep(
                "treasury_get_budget",
                "Receipts, outlays and the deficit by fiscal year",
                {},
            ),
            PlanStep(
                "treasury_get_budget_breakdown",
                "Receipts by source and outlays by function. Pass a September in "
                "`months` for a full fiscal year",
                {},
            ),
        ),
        (
            "This is the federal budget deficit, not the trade deficit.",
            (
                "Fiscal years run from October to September. Do not compare a year that "
                "is not over with a full one."
            ),
        ),
    ),
    Topic(
        "Interest on the national debt",
        (
            "interest on the debt",
            "interest on the national debt",
            "interest on the federal debt",
            "interest on its debt",
            "interest payment",
            "interest expense",
            "net interest",
            "debt service",
        ),
        (
            PlanStep(
                "treasury_get_budget_breakdown",
                "Net interest, the figure the budget uses",
                {"categories": ["Net Interest"]},
            ),
            PlanStep(
                "treasury_get_interest_expense",
                "Gross interest by fiscal year, with what is paid to trust funds",
                {},
            ),
            PlanStep(
                "treasury_get_interest_rates",
                "The average rate paid on the debt",
                {"security": "Total Interest-bearing Debt"},
            ),
        ),
        (
            "Net and gross interest differ by hundreds of billions. Say which one it is.",
        ),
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
