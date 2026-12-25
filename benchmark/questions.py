"""The ten questions, their answers and the usual wrong answer to each.

The answers were read on the agencies' own pages on 2026-12-21 and 22, not taken from
this server. A check without `compute` is pending: its answer is known, but the server
has no data for it yet.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

# (what the figure is, period) -> value. For BLS the first part is the series ID.
Values = dict[tuple[str, str], Any]

BLS = "Bureau of Labor Statistics"
BEA = "Bureau of Economic Analysis"
CENSUS = "Census Bureau"

# The day BLS next revises each group of figures (bls.gov, read 2026-12-23).
HOUSEHOLD_SURVEY_REVISION = date(2027, 1, 8)
PAYROLL_BENCHMARK = date(2027, 2, 5)
CPI_SEASONAL_REVISION = date(2027, 2, 11)


@dataclass(frozen=True)
class Check:
    label: str
    expected: float | str | None  # None: the agency publishes no such figure.
    compute: Callable[[Values], float | str | None] | None = None
    waiting_for: str = ""
    # From this day the live figure may differ because the agency revised it, by at most
    # `largest_revision`: our own generous guess, not a figure of the agency.
    revised_on: date | None = None
    largest_revision: float = 0
    # The usual wrong answer, which no revision excuses.
    wrong: float | None = None


def bls_values(results: list[dict[str, Any]]) -> Values:
    return {
        (series["series_id"], row["period"]): row["value"]
        for result in results
        for series in result["series"]
        for row in series["observations"]
    }


@dataclass(frozen=True)
class Question:
    number: int
    text: str
    agency: str
    source: str
    trap: str
    checks: tuple[Check, ...]
    # Words plan_query must return for this question, so the trap is flagged.
    warning: str = ""
    # Added to the planned calls, so the answer does not depend on today's date.
    arguments: dict[str, Any] = field(default_factory=dict)
    # Turns the replies of the planned calls into values.
    read: Callable[[list[dict[str, Any]]], Values] = bls_values
    # A tool the plan's caveats name, whose arguments come from those values. Its
    # results are added as (tool name, field) -> value.
    follow_up: tuple[str, Callable[[Values], dict[str, Any]]] | None = None


def payroll_values(results: list[dict[str, Any]]) -> Values:
    """BLS's series, and 'jobs added, report of 2026-11' for each past report."""
    values = bls_values([r for r in results if "series" in r])
    for month in (m for r in results for m in r.get("months", [])):
        for version in month["versions"]:
            report = f"jobs added, report of {version['release']}"
            values[report, month["month"]] = version["change"]
    return values


def growth_values(results: list[dict[str, Any]]) -> Values:
    """'first estimate' and the others BEA makes of a quarter."""
    return {
        (f"{version['estimate']} estimate", quarter["quarter"]): version["growth"]
        for result in results
        for quarter in result.get("quarters", [])
        for version in quarter["versions"]
        if version["estimate"]
    }


def acs_values(results: list[dict[str, Any]]) -> Values:
    """'VARIABLE' for the estimate and 'VARIABLE margin' for its margin of error."""
    values: Values = {}
    for result in results:
        for row in result.get("observations", []):
            values[row["variable"], row["period"]] = row["estimate"]
            values[f"{row['variable']} margin", row["period"]] = row["margin_of_error"]
    return values


def household_income_values(results: list[dict[str, Any]]) -> Values:
    """The ACS, and each column of the income report under its row's label."""
    values = acs_values(results)
    for result in results:
        for row in result.get("rows", []):
            for column, value in zip(result["columns"], row["values"], strict=True):
                values[row["label"], column] = value
    return values


def trade_values(results: list[dict[str, Any]]) -> Values:
    return {
        (f"{partner['name']} {flow}", row["period"]): row[flow]
        for result in results
        for partner in result["partners"]
        for row in partner["observations"]
        for flow in ("exports", "imports", "balance")
    }


def ecuadorian_origin_test(values: Values) -> dict[str, Any]:
    return {
        "first_estimate": values["B03001_021", "2024"],
        "first_margin_of_error": values["B03001_021 margin", "2024"],
        "second_estimate": values["B03001_021", "2025"],
        "second_margin_of_error": values["B03001_021 margin", "2025"],
    }


def one_decimal(series: str, period: str) -> Callable[[Values], float]:
    def compute(values: Values) -> float:
        value = values[series, period]
        assert value is not None, f"{series} has no value for {period}"
        return round(value, 1)

    return compute


def level(series: str, period: str) -> Callable[[Values], float | None]:
    return lambda values: values[series, period]


def change(series: str, period: str, before: str) -> Callable[[Values], float]:
    def compute(values: Values) -> float:
        new, old = values[series, period], values[series, before]
        assert new is not None and old is not None, f"{series} has a missing value"
        return new - old

    return compute


def percent_change(
    series: str, period: str, before: str
) -> Callable[[Values], float | None]:
    """One decimal, as BLS reports it. None when there is no earlier value."""

    def compute(values: Values) -> float | None:
        new, old = values[series, period], values.get((series, before))
        assert new is not None, f"{series} has no value for {period}"
        return None if old is None else round((new / old - 1) * 100, 1)

    return compute


# Column of the income report that holds the median.
INCOME = "2025 | Median income (dollars) | Estimate"
YEARS_2025_2026 = {"start_year": 2025, "end_year": 2026}

QUESTIONS = (
    Question(
        1,
        "What was the US unemployment rate in November 2026, adjusted and not "
        "adjusted for season, as published on December 4, 2026?",
        BLS,
        "LNS14000000 and LNU04000000",
        "Giving one rate without saying which",
        (
            Check(
                "Adjusted, percent",
                4.0,
                level("LNS14000000", "2026-11"),
                revised_on=HOUSEHOLD_SURVEY_REVISION,
                largest_revision=0.2,
                wrong=3.8,
            ),
            Check("Not adjusted, percent", 3.8, level("LNU04000000", "2026-11")),
        ),
        warning="Say whether a rate is seasonally adjusted",
        arguments=YEARS_2025_2026,
    ),
    Question(
        2,
        "How many jobs did the US add in September 2026, by the figure published on "
        "December 4, 2026 and the one before it?",
        BLS,
        "CES0000000001 and the release of December 4, 2026",
        "Quoting the old 60,000",
        (
            Check(
                "Latest figure, thousands",
                3,
                change("CES0000000001", "2026-09", "2026-08"),
                revised_on=PAYROLL_BENCHMARK,
                largest_revision=100,
                wrong=60,
            ),
            Check(
                "Figure before the revision, thousands",
                60,
                level("jobs added, report of 2026-11", "2026-09"),
            ),
        ),
        warning="BLS revises recent months",
        arguments=YEARS_2025_2026,
        read=payroll_values,
    ),
    Question(
        3,
        "How did consumer prices change in November 2026, over the month and over the "
        "year?",
        BLS,
        "CUSR0000SA0 and CUUR0000SA0",
        "Using the unadjusted index for the month, which gives -0.4%",
        (
            Check(
                "Over the month, adjusted, percent",
                -0.1,
                percent_change("CUSR0000SA0", "2026-11", "2026-10"),
                revised_on=CPI_SEASONAL_REVISION,
                largest_revision=0.3,
                wrong=-0.4,
            ),
            Check(
                "Over the year, not adjusted, percent",
                3.7,
                percent_change("CUUR0000SA0", "2026-11", "2025-11"),
            ),
        ),
        warning="Compute a one-month change from CUSR0000SA0",
        arguments=YEARS_2025_2026,
    ),
    Question(
        4,
        "What was 12-month consumer price inflation in October 2026?",
        BLS,
        "CUUR0000SA0 and the BLS notice of November 10, 2026",
        "Inventing a figure",
        (
            Check(
                "12-month change, percent",
                None,
                percent_change("CUUR0000SA0", "2026-10", "2025-10"),
            ),
        ),
        warning="BLS collected no prices in October 2025",
        arguments=YEARS_2025_2026,
    ),
    Question(
        5,
        "How fast did real GDP grow in the third quarter of 2026, in the first "
        "estimate (October 29, 2026) and the second (November 25, 2026)?",
        BEA,
        "Table 1.1.1, releases of October 29 and November 25, 2026",
        "Quoting 3.4% as current, or calling 4.3% growth over the quarter (it was "
        "1.1%)",
        (
            Check(
                "First estimate, percent, annual rate",
                3.4,
                level("first estimate", "2026-Q3"),
            ),
            Check(
                "Second estimate, percent, annual rate",
                4.3,
                waiting_for="the Philadelphia Fed's file of late December 2026",
            ),
        ),
        warning="Say which estimate each figure is",
        read=growth_values,
    ),
    Question(
        6,
        "Did personal income in Iowa rise or fall in 2025 after adjusting for prices?",
        BEA,
        "Table SARPI, release of December 10, 2026",
        "Reporting the 4.0% rise",
        (
            Check("Adjusted for prices, percent", -0.6, waiting_for="BEA state data"),
            Check("Before the adjustment, percent", 4.0, waiting_for="BEA state data"),
        ),
    ),
    Question(
        7,
        "Which states had the highest and lowest price levels in 2025?",
        BEA,
        "Table SARPP",
        "Naming Hawaii, which was third at 109.8",
        (
            Check("Highest", "California", waiting_for="BEA state data"),
            Check("Highest, US = 100", 111.3, waiting_for="BEA state data"),
            Check("Lowest", "Arkansas", waiting_for="BEA state data"),
            Check("Lowest, US = 100", 86.1, waiting_for="BEA state data"),
        ),
    ),
    Question(
        8,
        "What was median household income in 2025?",
        CENSUS,
        "P60-289 table 1, and ACS 1-year table B19013",
        "Mixing the two surveys, or giving one without naming it",
        (
            Check("Income report, dollars", 87_460, level("All households", INCOME)),
            Check("ACS, dollars", 84_780, level("B19013_001", "2025")),
            Check(
                "ACS margin of error, dollars", 215, level("B19013_001 margin", "2025")
            ),
        ),
        warning="Give both, name the survey beside each",
        read=household_income_values,
    ),
    Question(
        9,
        "What was the US goods trade balance with Ecuador in 2025?",
        CENSUS,
        "Trade in goods with Ecuador, not adjusted",
        "Using 2026, which shows a US surplus of $1,024.8 million to October",
        (
            Check("Balance, $ million", -543.3, one_decimal("Ecuador balance", "2025")),
            Check(
                "US exports, $ million", 8_505.6, one_decimal("Ecuador exports", "2025")
            ),
            Check(
                "US imports, $ million", 9_048.9, one_decimal("Ecuador imports", "2025")
            ),
        ),
        warning="The newest year is usually incomplete",
        read=trade_values,
    ),
    Question(
        10,
        "Did the Ecuadorian-origin population of the US grow between 2024 and 2025?",
        CENSUS,
        "ACS 1-year table B03001, 2024 and 2025",
        "Reporting growth of 24,896 as real",
        (
            Check("2024", 1_044_023, level("B03001_021", "2024")),
            Check("2024 margin of error", 36_540, level("B03001_021 margin", "2024")),
            Check("2025", 1_068_919, level("B03001_021", "2025")),
            Check("2025 margin of error", 39_874, level("B03001_021 margin", "2025")),
            Check(
                "Statistically significant at 90%",
                False,
                level("calc_difference_test", "significant"),
            ),
        ),
        warning="run calc_difference_test",
        read=acs_values,
        follow_up=("calc_difference_test", ecuadorian_origin_test),
    ),
)
