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
        "Industrial production and capacity utilization",
        (
            "industrial production",
            "industrial output",
            "industrial capacity",
            "factory output",
            "factory production",
            "manufacturing output",
            "manufacturing production",
            "mining output",
            "capacity utilization",
            "vehicle assembly",
            "vehicle assemblies",
            "vehicle production",
            "car production",
            "auto production",
            "g.17",
        ),
        (
            PlanStep(
                "frb_get_series",
                "Industrial production, total and manufacturing, and capacity "
                "utilization, all adjusted for season",
                {"series_names": ["IP.B50001.S", "IP.B00004.S", "CAPUTL.B50001.S"]},
            ),
            PlanStep(
                "frb_search_series",
                "The series of one industry or product. Replace the query",
                {"query": "motor vehicle assemblies"},
            ),
        ),
        (
            (
                "Production is an index, not a rate or a dollar amount. Compute percent "
                "changes from the adjusted index and say they are computed. Capacity "
                "utilization is a percent: give its change in percentage points."
            ),
            (
                "The Board revises recent months in each release, and longer spans once a "
                "year. Do not repeat a figure from an earlier release as if it stood."
            ),
        ),
    ),
    Topic(
        "Consumer credit",
        (
            "consumer credit",
            "consumer debt",
            "household debt",
            "consumer borrowing",
            "credit card",
            "revolving credit",
            "nonrevolving credit",
            "student loan",
            "student debt",
            "auto loan",
            "car loan",
            "personal loan",
            "g.19",
        ),
        (
            PlanStep(
                "frb_get_series",
                "Consumer credit outstanding: total, revolving (mostly credit cards) "
                "and nonrevolving, adjusted for season",
                {"series_names": ["DTCTL.M", "DTCTLR.M", "DTCTLN.M"]},
            ),
            PlanStep(
                "frb_get_series",
                "Its growth, as an annual rate",
                {
                    "series_names": [
                        "DTCTL_@%A_BA.M",
                        "DTCTLR_@%A_BA.M",
                        "DTCTLN_@%A_BA.M",
                    ]
                },
            ),
            PlanStep(
                "frb_get_series",
                "Student loans, motor vehicle loans, and the interest rates on credit "
                "cards, 60-month new car loans and personal loans",
                {
                    "series_names": [
                        "DTCTLNS_N.M",
                        "DTCTLNV_N.M",
                        "RIFSPBCICCI_N.M",
                        "RIFLPBCIANM60_N.M",
                        "RIFLPBCIPLM24_N.M",
                    ]
                },
            ),
        ),
        (
            (
                "Consumer credit leaves out mortgages and other loans secured by real "
                "estate, so it is not total household debt."
            ),
            (
                "For growth, use the Board's own percent-change series. It removes breaks "
                "in the data, which a change computed from the levels would count."
            ),
            (
                "Student loans, motor vehicle loans and interest rates come out once a "
                "quarter. Give the month of the figure."
            ),
        ),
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
