"""Curated map from everyday words to the calls that answer them.

A term matches whole words, singular or plural. tests/test_planner.py checks that
every tool named here exists and that this server can describe every series ID.
"""

from collections.abc import Callable
from typing import Any, NamedTuple

from unitedstats.bls import search
from unitedstats.bls.series import BY_ID


class PlanStep(NamedTuple):
    tool: str
    purpose: str
    arguments: dict[str, Any]


class Topic(NamedTuple):
    label: str
    terms: tuple[str, ...]
    steps: tuple[PlanStep, ...]
    caveats: tuple[str, ...] = ()
    # For steps whose arguments depend on the question. Added after `steps`.
    build: Callable[[str], tuple[PlanStep, ...]] | None = None


class Gap(NamedTuple):
    label: str
    terms: tuple[str, ...]
    agency: str
    url: str


def _series(purpose: str, *series_ids: str) -> PlanStep:
    return PlanStep("bls_get_series", purpose, {"series_ids": list(series_ids)})


# What one BLS call takes without a key.
IDS_PER_CALL = 25


def _found(
    purpose: str, find: Callable[[str], search.Found]
) -> Callable[[str], tuple[PlanStep, ...]]:
    """Steps for the series of the state, industry or occupation a question names."""

    def build(question: str) -> tuple[PlanStep, ...]:
        ids = [
            series.series_id
            for series in find(question).series
            if series.series_id not in BY_ID
        ]
        # A comparison of every state needs the newest figure, not three years of each.
        tool = "bls_get_latest" if len(ids) > IDS_PER_CALL else "bls_get_series"
        return tuple(
            PlanStep(tool, purpose, {"series_ids": ids[i : i + IDS_PER_CALL]})
            for i in range(0, len(ids), IDS_PER_CALL)
        )

    return build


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
        (
            "Say whether a rate is seasonally adjusted: the two versions differ.",
            (
                "State rates come from a different programme (LAUS) than the national "
                "rate, and the newest month is preliminary."
            ),
        ),
        _found("The same measure for the states in the question", search.local_series),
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
        (
            "wage",
            "earnings",
            "earn",
            "hourly pay",
            "pay",
            "paid",
            "salary",
            "salaries",
            "hours worked",
            "occupation",
        ),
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
        (
            "These are in current dollars, not adjusted for inflation.",
            (
                "Wages by occupation (series starting with OE) are for May of the year "
                "shown, before tax, and leave out the self-employed. Say whether you "
                "give the median or the mean. Some occupations, such as teachers, have "
                "yearly wages only: the footnote of a missing value says why."
            ),
            (
                "For an occupation that no step names, call bls_search_series with it. "
                "BLS serves only the latest year of these wages, so do not claim a trend."
            ),
        ),
        _found("Wages of the occupation in the question", search.wage_series),
    ),
    Topic(
        "Job openings and quits",
        (
            "job opening",
            "jolts",
            "vacancy",
            "vacancies",
            "quit",
            "resignation",
            "hires",
            "layoff",
            "laid off",
            "job separation",
            "labor turnover",
            "job turnover",
        ),
        (
            _series(
                "Job openings, hires, quits and layoffs, in thousands",
                "JTS000000000000000JOL",
                "JTS000000000000000HIL",
                "JTS000000000000000QUL",
                "JTS000000000000000LDL",
            ),
        ),
        (
            (
                "Openings are counted on the last business day of the month; hires, "
                "quits and layoffs over the whole month. Say whether a figure is a level "
                "or a rate."
            ),
            search.STATE_TURNOVER_NOTE,
        ),
        _found(
            "The rates, or the industry or state in the question",
            search.turnover_series,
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
