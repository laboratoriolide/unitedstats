"""Questions 11 to 66, over every agency the server reads.

The answers were read on the agencies' own pages on 2026-12-24, before the questions
were run, and never taken from this server. The questions are worded as a person would
ask them, not with the words plan_query looks for. Do not reword one to make it pass.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from benchmark.questions import (
    BEA,
    BLS,
    CENSUS,
    HOUSEHOLD_SURVEY_REVISION,
    PAYROLL_BENCHMARK,
)

# One line of a reply, with the fields of what it sits in: {"state": "TX", "year": 2023}
Row = dict[str, Any]
Find = Callable[[list[Row]], Any]

NYFED = "Federal Reserve Bank of New York"
BOARD = "Federal Reserve Board"
TREASURY = "Department of the Treasury"
FHFA = "Federal Housing Finance Agency"
CDC = "National Center for Health Statistics (CDC)"
DHS = "Department of Homeland Security"
FEMA = "Federal Emergency Management Agency"
IRS = "Internal Revenue Service"
FDIC = "Federal Deposit Insurance Corporation"
USASPENDING = "USAspending"
USDA = "Department of Agriculture"
NOAA = "National Oceanic and Atmospheric Administration"


@dataclass(frozen=True)
class Figure:
    label: str
    expected: float | str
    find: Find
    tolerance: float = 0
    # Why the figure may differ from the published one. Required with a tolerance.
    why: str = ""
    # From this day the live figure may differ because the agency revised it, by at most
    # `largest_revision`: our own generous guess, not a figure of the agency.
    revised_on: date | None = None
    largest_revision: float = 0
    # From this day the source has only a newer period, so the figure may be missing.
    replaced_on: date | None = None


@dataclass(frozen=True)
class WideQuestion:
    number: int
    text: str
    agency: str
    source: str
    # The tool the plan must name. Empty if the server has no data for the question:
    # then the plan must name the agency among what it does not cover.
    tool: str = ""
    # The call that answers it, used when the plan's own calls do not.
    arguments: dict[str, Any] = field(default_factory=dict)
    figures: tuple[Figure, ...] = ()
    # Words the plan must return, so the usual mistake is flagged.
    warning: str = ""


def rows(reply: Any, above: Row | None = None) -> list[Row]:
    """Every list of a reply as flat rows. {"left": {"people": 5}} is `left.people`."""

    def flat(item: dict[str, Any], prefix: str = "") -> Row:
        found: Row = {}
        for key, value in item.items():
            if isinstance(value, dict):
                found |= flat(value, f"{prefix}{key}.")
            elif not isinstance(value, list):
                found[prefix + key] = value
        return found

    line = (above or {}) | flat(reply)
    if isinstance(reply.get("columns"), list) and isinstance(reply.get("rows"), list):
        # A printed table: the headings once, and the values of each row in a list.
        named = [
            {**row, **dict(zip(reply["columns"], row["values"], strict=True))}
            for row in reply["rows"]
            if isinstance(row.get("values"), list)
        ]
        reply = {**reply, "rows": named or reply["rows"]}
    lists = [
        item
        for value in reply.values()
        if isinstance(value, list)
        for item in value
        if isinstance(item, dict)
    ]
    return [line, *(row for item in lists for row in rows(item, line))]


def _matching(found: list[Row], name: str, where: Row) -> list[Row]:
    return [
        row
        for row in found
        if name in row and all(k in row and row[k] == v for k, v in where.items())
    ]


def one(
    name: str, /, scale: float = 1, digits: int | None = None, **where: Any
) -> Find:
    """The only value of a field in the rows that match, divided by `scale`."""

    def find(found: list[Row]) -> Any:
        values = {row[name] for row in _matching(found, name, where)}
        if not values - {None}:
            raise LookupError(f"no {name} for {where}")
        if len(values) > 1:
            raise LookupError(f"several values of {name} for {where}")
        value = values.pop()
        if isinstance(value, str):
            return value
        return value / scale if digits is None else round(value / scale, digits)

    return find


def change(series: str, period: str, before: str, digits: int = 1) -> Find:
    """The change in a BLS or Federal Reserve Board series, in its own units."""

    def find(found: list[Row]) -> float:
        return round(
            _value(found, series, period) - _value(found, series, before), digits
        )

    return find


def percent(series: str, period: str, before: str) -> Find:
    """One decimal, as the agencies print it."""

    def find(found: list[Row]) -> float:
        new, old = _value(found, series, period), _value(found, series, before)
        return round((new / old - 1) * 100, 1)

    return find


def _value(found: list[Row], series: str, period: str) -> float:
    name = "series_id" if any("series_id" in row for row in found) else "series_name"
    return one("value", **{name: series, "period": period})(found)


def most(
    name: str,
    by: str,
    /,
    lowest: bool = False,
    leave_out: str = "",
    among: str = "",
    **where: Any,
) -> Find:
    """The `name` of the row with the highest value of `by`.

    `among` keeps the names that start with it, `leave_out` drops one.
    """

    def find(found: list[Row]) -> Any:
        matching = [r for r in _matching(found, by, where) if r[by] is not None]
        matching = [row for row in matching if row.get(name) != leave_out]
        matching = [row for row in matching if str(row.get(name)).startswith(among)]
        if len({row.get(name) for row in matching}) < 2:
            raise LookupError(f"nothing to rank by {by} for {where}")
        return (min if lowest else max)(matching, key=lambda row: row[by])[name]

    return find


def raises_in(year: int) -> Find:
    def find(found: list[Row]) -> int:
        days = {row["date"] for row in found if row.get("direction") == "raised"}
        if not days:
            raise LookupError("no changes of the target")
        return sum(day.startswith(str(year)) for day in days)

    return find


def bls(series: list[str], start: int = 2025) -> dict[str, Any]:
    return {"series_ids": series, "start_year": start, "end_year": 2026}


CPI = "https://www.bls.gov/news.release/cpi.nr0.htm"
JOLTS = "https://www.bls.gov/news.release/jolts.nr0.htm"
STATE_JOBS = "https://www.bls.gov/news.release/laus.nr0.htm"
POPULATION = (
    "https://www.census.gov/newsroom/press-releases/2026/"
    "net-international-migration-historic-low.html"
)
G19 = "https://www.federalreserve.gov/releases/g19/current/"
MTS = (
    "https://fiscaldata.treasury.gov/static-data/published-reports/mts/"
    "MonthlyTreasuryStatement_202609.pdf"
)
HPI = "FHFA House Price Index release, 2026-11-24"
DEATHS_2025 = "https://www.cdc.gov/nchs/products/databriefs/db581.htm"
DEATHS_2017 = "https://www.cdc.gov/nchs/data/dvs/lcod/LCWK2_HR_2017-a.pdf"
QBP = "https://content.govdelivery.com/accounts/USFDIC/bulletins/4333b7d"

PROVISIONAL = "CDC keeps updating provisional figures"
MONTHLY = "the Board revises recent months in each release"
ALL_RACES = "All races and origins"
QUITS = "JTS000000000000000QUL"
OPENINGS = "JTS000000000000000JOL"
NURSES = "OEUN0000000000000291141"
# USDA repeats the BLS price changes, for the newest month only.
NOVEMBER = {"latest.month": "2026-11"}
NEXT_CPI = date(2027, 1, 12)
JOLTS_REVISION = date(2027, 1, 5)
STATE_REVISION = date(2027, 1, 20)

QUESTIONS = (
    WideQuestion(
        11,
        "What was core inflation over the past year?",
        BLS,
        CPI,
        "bls_get_series",
        bls(["CUUR0000SA0L1E"]),
        (
            Figure(
                "Prices without food and energy, 12 months to November 2026, %",
                2.9,
                percent("CUUR0000SA0L1E", "2026-11", "2025-11"),
            ),
        ),
        "Compute a one-month change from CUSR0000SA0",
    ),
    WideQuestion(
        12,
        "How much more expensive are groceries and restaurant food than a year ago?",
        BLS,
        "https://www.bls.gov/news.release/cpi.t02.htm",
        "ers_get_food_prices",
        {"items": ["All food"]},
        (
            Figure(
                "Food, 12 months to November 2026, %",
                3.4,
                one("latest.from_year_earlier", 1, 1, item="All food", **NOVEMBER),
                replaced_on=NEXT_CPI,
            ),
        ),
    ),
    WideQuestion(
        13,
        "How much have egg prices changed in the past year?",
        BLS,
        "https://www.bls.gov/news.release/cpi.t02.htm",
        "ers_get_food_prices",
        {"items": ["Eggs"]},
        (
            Figure(
                "Eggs, 12 months to November 2026, %",
                -11.8,
                one("latest.from_year_earlier", 1, 1, item="Eggs", **NOVEMBER),
                replaced_on=NEXT_CPI,
            ),
        ),
    ),
    WideQuestion(
        14,
        "How many job openings were there in the US in October 2026?",
        BLS,
        JOLTS,
        "bls_get_series",
        bls([OPENINGS, QUITS]),
        (
            Figure(
                "Openings, October 2026, millions",
                7.7,
                one("value", 1000, 1, series_id=OPENINGS, period="2026-10"),
                revised_on=JOLTS_REVISION,
                largest_revision=0.5,
            ),
            Figure(
                "People who quit, October 2026, millions",
                3.3,
                one("value", 1000, 1, series_id=QUITS, period="2026-10"),
                revised_on=JOLTS_REVISION,
                largest_revision=0.3,
            ),
        ),
        "last business day of the month",
    ),
    WideQuestion(
        15,
        "How much did producer prices rise over the past year?",
        BLS,
        "https://www.bls.gov/news.release/ppi.htm",
        "bls_get_series",
        bls(["WPUFD4", "WPSFD4"]),
        (
            Figure(
                "Final demand, not adjusted, 12 months to November 2026, %",
                5.7,
                percent("WPUFD4", "2026-11", "2025-11"),
                revised_on=date(2027, 4, 1),
                largest_revision=0.5,
            ),
            Figure(
                "Final demand, seasonally adjusted, November 2026, %",
                -0.1,
                percent("WPSFD4", "2026-11", "2026-10"),
                revised_on=date(2027, 1, 14),
                largest_revision=0.5,
            ),
        ),
        "index level, not a rate",
    ),
    WideQuestion(
        16,
        "What is the average hourly pay of US workers?",
        BLS,
        "https://www.bls.gov/news.release/empsit.nr0.htm",
        "bls_get_series",
        bls(["CES0500000003"]),
        (
            Figure(
                "Average hourly earnings, November 2026, dollars",
                38.10,
                one("value", series_id="CES0500000003", period="2026-11"),
                revised_on=HOUSEHOLD_SURVEY_REVISION,
                largest_revision=0.3,
            ),
            Figure(
                "Change over 12 months, %",
                3.0,
                percent("CES0500000003", "2026-11", "2025-11"),
                revised_on=HOUSEHOLD_SURVEY_REVISION,
                largest_revision=0.5,
            ),
        ),
        "not adjusted for inflation",
    ),
    WideQuestion(
        17,
        "Which state had the highest unemployment rate in November 2026?",
        BLS,
        STATE_JOBS,
        "bls_get_latest",
        {"series_ids": ["LASST110000000000003", "LASST460000000000003"]},
        (
            Figure(
                "Highest: District of Columbia",
                "LASST110000000000003",
                most("series_id", "value", among="LASST", period="2026-11"),
            ),
            Figure(
                "Its rate, %",
                5.2,
                one("value", series_id="LASST110000000000003", period="2026-11"),
                revised_on=STATE_REVISION,
                largest_revision=0.4,
            ),
            Figure(
                "South Dakota, the lowest, %",
                2.0,
                one("value", series_id="LASST460000000000003", period="2026-11"),
                revised_on=STATE_REVISION,
                largest_revision=0.4,
            ),
        ),
        "the newest month is preliminary",
    ),
    WideQuestion(
        18,
        "How much do registered nurses earn?",
        BLS,
        "https://www.bls.gov/ooh/healthcare/registered-nurses.htm",
        "bls_get_series",
        bls([f"{NURSES}13", f"{NURSES}04"]),
        (
            Figure(
                "Median yearly wage, May 2025, dollars",
                97_550,
                one("value", series_id=f"{NURSES}13", period="2025"),
                replaced_on=date(2027, 4, 1),
            ),
            Figure(
                "Mean yearly wage, May 2025, dollars",
                101_420,
                one("value", series_id=f"{NURSES}04", period="2025"),
                replaced_on=date(2027, 4, 1),
            ),
        ),
        "Say whether you give the median or the mean",
    ),
    WideQuestion(
        19,
        "How fast did labor productivity grow in the third quarter of 2026?",
        BLS,
        "https://www.bls.gov/news.release/prod2.nr0.htm",
        "bls_get_series",
        bls(["PRS85006092"]),
        (
            Figure(
                "Yearly rate, revised, third quarter of 2026, %",
                4.9,
                one("value", series_id="PRS85006092", period="2026-Q3"),
                revised_on=date(2027, 2, 4),
                largest_revision=2,
            ),
        ),
        "percent changes from the previous quarter",
    ),
    WideQuestion(
        20,
        "How much did employers' labor costs rise in the year to September 2026?",
        BLS,
        "https://www.bls.gov/news.release/eci.nr0.htm",
        "bls_get_series",
        bls(["CIU1010000000000I"]),
        (
            Figure(
                "Employment Cost Index, not adjusted, 12 months, %",
                3.4,
                percent("CIU1010000000000I", "2026-Q3", "2025-Q3"),
            ),
        ),
    ),
    WideQuestion(
        21,
        "How many jobs did the US economy lose in November 2026?",
        BLS,
        "https://www.bls.gov/news.release/empsit.nr0.htm",
        "bls_get_series",
        bls(["CES0000000001"]),
        (
            Figure(
                "Change in payroll jobs, November 2026, thousands",
                -6,
                change("CES0000000001", "2026-11", "2026-10", 0),
                revised_on=min(HOUSEHOLD_SURVEY_REVISION, PAYROLL_BENCHMARK),
                largest_revision=100,
            ),
        ),
        "Jobs added in a month is that month minus the one before",
    ),
    WideQuestion(
        22,
        "What is the population of the United States?",
        CENSUS,
        POPULATION,
        "census_get_population",
        {"geographies": ["United States"], "years": [2026]},
        (
            Figure(
                "July 1, 2026, millions",
                342.3,
                one("population", 1e6, 1, geography="United States", year=2026),
            ),
            Figure(
                "Change in a year",
                507_881,
                one("change", geography="United States", year=2026),
            ),
        ),
        "never subtract figures of two vintages",
    ),
    WideQuestion(
        23,
        "Which state gained the most people last year?",
        CENSUS,
        POPULATION,
        "census_get_population",
        {"geographies": ["all states"], "years": [2026], "rank_by": "change"},
        (
            Figure(
                "State with the largest gain, 2026",
                "Texas",
                most("geography", "change", year=2026),
            ),
            Figure("Its gain", 188_429, one("change", geography="Texas", year=2026)),
        ),
    ),
    WideQuestion(
        24,
        "Which states lost the most population in 2026?",
        CENSUS,
        POPULATION,
        "census_get_population",
        {
            "geographies": ["all states"],
            "years": [2026],
            "rank_by": "change",
            "lowest": True,
        },
        (
            Figure(
                "State with the largest loss",
                "California",
                most("geography", "change", lowest=True, year=2026),
            ),
            Figure(
                "California", -128_853, one("change", geography="California", year=2026)
            ),
            Figure("New York", -47_690, one("change", geography="New York", year=2026)),
        ),
    ),
    WideQuestion(
        25,
        "Did more people move to the US than leave it in 2026?",
        CENSUS,
        POPULATION,
        "census_get_population",
        {"geographies": ["United States"], "years": [2026]},
        (
            Figure(
                "Net international migration, 2026",
                -28_344,
                one("international_migration", geography="United States", year=2026),
            ),
        ),
    ),
    WideQuestion(
        26,
        "What was the US trade deficit with China in 2025?",
        CENSUS,
        "https://www.census.gov/foreign-trade/balance/c5700.html",
        "census_get_trade",
        {"partners": ["China"], "start_year": 2024, "end_year": 2025},
        (
            Figure(
                "Balance, 2025, $ million",
                -202_674.1,
                one("balance", digits=1, name="China", period="2025"),
                0.15,
                "rounding",
                revised_on=date(2027, 6, 1),
                largest_revision=3_000,
            ),
            Figure(
                "Imports, 2025, $ million",
                308_651.9,
                one("imports", digits=1, name="China", period="2025"),
                0.15,
                "rounding",
                revised_on=date(2027, 6, 1),
                largest_revision=3_000,
            ),
        ),
        "negative is a U.S. deficit",
    ),
    WideQuestion(
        27,
        "What is the median household income in Texas?",
        CENSUS,
        "https://www2.census.gov/library/publications/2026/demo/acsbr-028.pdf",
        "census_get_acs",
        {"variables": ["B19013_001"], "geographies": ["Texas"], "years": [2025]},
        (
            Figure(
                "2025, dollars",
                82_625,
                one(
                    "estimate", variable="B19013_001", geography="Texas", period="2025"
                ),
            ),
            Figure(
                "Margin of error, dollars",
                670,
                one(
                    "margin_of_error",
                    variable="B19013_001",
                    geography="Texas",
                    period="2025",
                ),
            ),
        ),
        "Each ACS year is in its own dollars",
    ),
    WideQuestion(
        28,
        "Is Mississippi the poorest state by household income?",
        CENSUS,
        "https://www2.census.gov/library/publications/2026/demo/acsbr-028.pdf",
        "census_get_acs",
        {"variables": ["B19013_001"], "geographies": ["all states"], "years": [2025]},
        (
            Figure(
                "State with the lowest median, 2025",
                "Mississippi",
                most(
                    "geography",
                    "estimate",
                    lowest=True,
                    variable="B19013_001",
                    period="2025",
                    # Not a state, and well below all of them.
                    leave_out="Puerto Rico",
                ),
            ),
            Figure(
                "Its median, dollars",
                59_346,
                one(
                    "estimate",
                    variable="B19013_001",
                    geography="Mississippi",
                    period="2025",
                ),
            ),
        ),
    ),
    WideQuestion(
        29,
        "What is the Fed's target interest rate now?",
        NYFED,
        "https://www.federalreserve.gov/monetarypolicy/openmarket.htm",
        "nyfed_get_target_changes",
        {"start_date": "2026-01-01"},
        (
            Figure(
                "Bottom of the range since December 2026, %",
                4.0,
                one("low", date="2026-12-10"),
            ),
            Figure(
                "Top of the range since December 2026, %",
                4.25,
                one("high", date="2026-12-10"),
            ),
        ),
        "The target range is what the Fed sets",
    ),
    WideQuestion(
        30,
        "How many times did the Fed raise rates in 2022?",
        NYFED,
        "https://www.federalreserve.gov/monetarypolicy/openmarket.htm",
        "nyfed_get_target_changes",
        {"start_date": "2022-01-01", "end_date": "2022-12-31"},
        (Figure("Raises in 2022", 7, raises_in(2022)),),
    ),
    WideQuestion(
        31,
        "What was the effective federal funds rate on December 16, 2026?",
        NYFED,
        "https://www.federalreserve.gov/releases/h15/",
        "nyfed_get_rates",
        {"rates": ["EFFR"], "start_date": "2026-12-16", "end_date": "2026-12-16"},
        (
            Figure(
                "Effective rate, %", 4.14, one("value", rate="EFFR", date="2026-12-16")
            ),
        ),
        "The newest rate is for the business day before",
    ),
    WideQuestion(
        32,
        "Is US factory output growing?",
        BOARD,
        "https://www.federalreserve.gov/releases/g17/current/g17.txt",
        "frb_get_series",
        {"series_names": ["IP.B50001.S", "IP.B00004.S", "CAPUTL.B50001.S"]},
        (
            Figure(
                "Manufacturing, November 2026, % in a month",
                -0.2,
                percent("IP.B00004.S", "2026-11", "2026-10"),
                revised_on=date(2027, 1, 15),
                largest_revision=0.6,
            ),
            Figure(
                "All industry, 12 months to November 2026, %",
                1.8,
                percent("IP.B50001.S", "2026-11", "2025-11"),
                revised_on=date(2027, 1, 15),
                largest_revision=1.5,
            ),
            Figure(
                "Capacity in use, November 2026, %",
                76.7,
                one("value", 1, 1, series_name="CAPUTL.B50001.S", period="2026-11"),
                revised_on=date(2027, 1, 15),
                largest_revision=1.5,
            ),
        ),
        "Production is an index",
    ),
    WideQuestion(
        33,
        "How much credit card debt do Americans have?",
        BOARD,
        G19,
        "frb_get_series",
        {"series_names": ["DTCTL.M", "DTCTLR.M"]},
        (
            Figure(
                "Revolving credit, October 2026, $ billion",
                1361.3,
                one("value", 1000, 1, series_name="DTCTLR.M", period="2026-10"),
                revised_on=date(2027, 1, 8),
                largest_revision=40,
            ),
            Figure(
                "All consumer credit, October 2026, $ billion",
                5224.4,
                one("value", 1000, 1, series_name="DTCTL.M", period="2026-10"),
                revised_on=date(2027, 1, 8),
                largest_revision=100,
            ),
        ),
        "leaves out mortgages",
    ),
    WideQuestion(
        34,
        "What is the average credit card interest rate?",
        BOARD,
        G19,
        "frb_get_series",
        {"series_names": ["RIFSPBCICC_N.M", "RIFSPBCICCI_N.M"]},
        (
            Figure(
                "All accounts, August 2026, %",
                21.19,
                one("value", 1, 2, series_name="RIFSPBCICC_N.M", period="2026-08"),
            ),
            Figure(
                "Accounts that pay interest, August 2026, %",
                22.36,
                one("value", 1, 2, series_name="RIFSPBCICCI_N.M", period="2026-08"),
            ),
        ),
        "Give the month of the figure",
    ),
    WideQuestion(
        35,
        "How much do Americans owe in student loans?",
        BOARD,
        G19,
        "frb_get_series",
        {"series_names": ["DTCTLNS_N.M"]},
        (
            Figure(
                "Student loans, September 2026, $ billion",
                1883.6,
                one("value", 1000, 1, series_name="DTCTLNS_N.M", period="2026-09"),
                revised_on=date(2027, 2, 5),
                largest_revision=40,
            ),
        ),
        "come out once a quarter",
    ),
    WideQuestion(
        36,
        "How big was the national debt at the end of June 2026?",
        TREASURY,
        "https://fiscaldata.treasury.gov/static-data/published-reports/"
        "schedules-fed-debt-monthly/SchedulesFederalDebt_Monthly_202606.pdf",
        "treasury_get_debt",
        {"frequency": "month_end", "start": "2026-06", "end": "2026-06"},
        (
            Figure(
                "Total, June 30, 2026, $ million",
                39_462_398,
                one("total", 1e6, 0, date="2026-06-30"),
            ),
            Figure(
                "Held by the public, June 30, 2026, $ million",
                31_681_308,
                one("held_by_public", 1e6, 0, date="2026-06-30"),
            ),
        ),
        "debt held by the public does not",
    ),
    WideQuestion(
        37,
        "What was the federal budget deficit in fiscal year 2026?",
        TREASURY,
        MTS,
        "treasury_get_budget",
        {"frequency": "fiscal_year", "start": "2026", "end": "2026"},
        (
            Figure(
                "Deficit, $ million",
                1_992_473,
                one("deficit", 1e6, 0, period="FY2026"),
                4_500,
                "the November statement took $4 billion off for the Department of "
                "Education",
            ),
            Figure(
                "Receipts, $ million",
                5_403_327,
                one("receipts", 1e6, 0, period="FY2026"),
                1,
                "rounding",
            ),
        ),
        "not the trade deficit",
    ),
    WideQuestion(
        38,
        "How much did the government collect in tariffs in fiscal 2026?",
        TREASURY,
        MTS,
        "treasury_get_budget_breakdown",
        {"months": ["2026-09"], "categories": ["Customs Duties"]},
        (
            Figure(
                "Customs duties after refunds, $ million",
                173_219,
                one(
                    "fiscal_year_to_date",
                    1e6,
                    0,
                    month="2026-09",
                    category="Customs Duties",
                ),
                1,
                "rounding",
            ),
        ),
    ),
    WideQuestion(
        39,
        "How much does the US pay in interest on its debt?",
        TREASURY,
        MTS,
        "treasury_get_budget_breakdown",
        {"months": ["2026-09"], "categories": ["Net Interest"]},
        (
            Figure(
                "Net interest, fiscal 2026, $ billion",
                1052,
                one(
                    "fiscal_year_to_date",
                    1e9,
                    0,
                    month="2026-09",
                    category="Net Interest",
                ),
            ),
        ),
        "Net and gross interest differ",
    ),
    WideQuestion(
        40,
        "How much have house prices gone up in the last year?",
        FHFA,
        HPI,
        "fhfa_get_house_prices",
        {"places": ["USA"], "start": "2026-Q3", "end": "2026-Q3"},
        (
            Figure(
                "Third quarter of 2026, % in a year",
                2.5,
                one("change_year", 1, 1, place_id="USA", period="2026-Q3"),
                revised_on=date(2027, 2, 23),
                largest_revision=1,
            ),
            Figure(
                "Third quarter of 2026, % in a quarter",
                0.7,
                one("change_previous", 1, 1, place_id="USA", period="2026-Q3"),
                revised_on=date(2027, 2, 23),
                largest_revision=0.6,
            ),
        ),
        "not what a house costs",
    ),
    WideQuestion(
        41,
        "Which state had the fastest rising home prices in the third quarter of 2026?",
        FHFA,
        HPI,
        "fhfa_rank_house_prices",
        {"level": "state", "period": "2026-Q3"},
        (
            Figure(
                "State with the largest rise",
                "Alaska",
                one("name", rank=1, period="2026-Q3"),
            ),
            Figure("Its rise, %", 8.2, one("change_year", 1, 1, name="Alaska", rank=1)),
        ),
    ),
    WideQuestion(
        42,
        "Are homes getting cheaper in Washington, DC?",
        FHFA,
        HPI,
        "fhfa_rank_house_prices",
        {"level": "state", "period": "2026-Q3", "order": "lowest", "limit": 1},
        (
            Figure(
                "District of Columbia, third quarter of 2026, % in a year",
                -4.2,
                one("change_year", 1, 1, name="District of Columbia", period="2026-Q3"),
                revised_on=date(2027, 2, 23),
                largest_revision=2,
            ),
        ),
    ),
    WideQuestion(
        43,
        "What was the US fertility rate in 2025?",
        CDC,
        "https://www.cdc.gov/nchs/pressroom/releases/20260409.html",
        "cdc_get_birth_rates",
        {"start": "2025-12", "end": "2025-12"},
        (
            Figure(
                "Births per 1,000 women aged 15 to 44, 2025",
                53.1,
                one(
                    "rate",
                    month="2025-12",
                    race=ALL_RACES,
                    topic="General Fertility Rates",
                ),
                0.3,
                PROVISIONAL,
            ),
        ),
        "These are provisional figures",
    ),
    WideQuestion(
        44,
        "How many babies are born to teenagers in the US?",
        CDC,
        "https://www.cdc.gov/nchs/pressroom/releases/20260409.html",
        "cdc_get_birth_rates",
        {"topics": ["Teen Birth Rates"], "start": "2025-12", "end": "2025-12"},
        (
            Figure(
                "Births per 1,000 women aged 15 to 19, 2025",
                11.7,
                one("rate", month="2025-12", race=ALL_RACES, indicator="15-19 years"),
                0.1,
                PROVISIONAL,
            ),
        ),
    ),
    WideQuestion(
        45,
        "How many people died in the US in 2025?",
        CDC,
        DEATHS_2025,
        "cdc_get_deaths",
        {"frequency": "year", "start": "2025", "end": "2025"},
        (
            Figure(
                "Deaths, 2025",
                3_096_843,
                one("deaths", period="2025", state="United States"),
                31_000,
                PROVISIONAL,
            ),
        ),
        "All but the 1999 to 2017 figures are provisional",
    ),
    WideQuestion(
        46,
        "How many people died of suicide in the US in 2017?",
        CDC,
        DEATHS_2017,
        "cdc_get_leading_causes",
        {"causes": ["Suicide"], "start": "2017", "end": "2017"},
        (
            Figure(
                "Suicides, 2017",
                47_173,
                one("deaths", year="2017", state="United States", cause="Suicide"),
            ),
        ),
        "Compare places and years with the rates adjusted for age",
    ),
    WideQuestion(
        47,
        "What killed the most Americans in 2017?",
        CDC,
        DEATHS_2017,
        "cdc_get_leading_causes",
        {"start": "2017", "end": "2017"},
        (
            Figure(
                "Deaths from heart disease, 2017",
                647_457,
                one(
                    "deaths", year="2017", state="United States", cause="Heart disease"
                ),
            ),
            Figure(
                "Deaths from cancer, 2017",
                599_108,
                one("deaths", year="2017", state="United States", cause="Cancer"),
            ),
        ),
    ),
    WideQuestion(
        48,
        "How many people became US citizens in fiscal year 2024?",
        DHS,
        "https://www.uscis.gov/citizenship-resource-center/naturalization-statistics",
        "dhs_get_immigration",
        {"measure": "naturalizations", "countries": ["Total"], "start_year": 2024},
        (
            Figure(
                "Naturalized, fiscal 2024",
                818_500,
                one(
                    "persons",
                    country="Total",
                    fiscal_year=2024,
                    measure="naturalizations",
                ),
                500,
                "USCIS rounds to hundreds, and DHS counts again for its yearbook",
            ),
        ),
    ),
    WideQuestion(
        49,
        "How many people got green cards in fiscal 2023, and how many from Mexico?",
        DHS,
        "https://ohss.dhs.gov/sites/default/files/2024-09/"
        "2024_0906_plcy_lawful_permanent_residents_fy2023.pdf",
        "dhs_get_immigration",
        {
            "measure": "permanent_residents",
            "countries": ["Total", "Mexico"],
            "start_year": 2023,
            "end_year": 2023,
        },
        (
            Figure(
                "All countries",
                1_172_910,
                one(
                    "persons",
                    country="Total",
                    fiscal_year=2023,
                    measure="permanent_residents",
                ),
            ),
            Figure(
                "Born in Mexico",
                180_530,
                one(
                    "persons",
                    country="Mexico",
                    fiscal_year=2023,
                    measure="permanent_residents",
                ),
            ),
        ),
        "by country of birth",
    ),
    WideQuestion(
        50,
        "How many migrants were stopped at the southwest border in September 2023?",
        DHS,
        "https://www.cbp.gov/newsroom/national-media-release/"
        "cbp-releases-september-2023-monthly-update",
        "dhs_get_border_encounters",
        {
            "citizenships": ["Total"],
            "border": "southwest",
            "frequency": "month",
            "start_fiscal_year": 2023,
        },
        (
            Figure(
                "Encounters, September 2023",
                269_735,
                one(
                    "encounters",
                    border="southwest",
                    citizenship="Total",
                    period="2023-09",
                ),
                1_350,
                "CBP corrects its monthly counts later",
            ),
        ),
        "An encounter is an event, not a person",
    ),
    WideQuestion(
        51,
        "When was Hurricane Maria declared a disaster in Puerto Rico?",
        FEMA,
        "https://www.fema.gov/disaster/4339",
        "fema_search_disasters",
        {"query": "4339"},
        (
            Figure(
                "Date of the major disaster declaration",
                "2017-09-20",
                one("declared", disaster_number=4339),
            ),
        ),
        "FEMA's aid to date",
    ),
    WideQuestion(
        52,
        "What disasters were declared in North Carolina in 2024?",
        FEMA,
        "https://www.fema.gov/disaster/4827",
        "fema_search_disasters",
        {"states": ["North Carolina"], "start_year": 2024, "end_year": 2024},
        (
            Figure(
                "Date of the Helene declaration",
                "2024-09-28",
                one("declared", disaster_number=4827),
            ),
        ),
        "Count declarations, not events",
    ),
    WideQuestion(
        53,
        "How much income did Americans report on their taxes for 2023?",
        IRS,
        # IRS table by income percentile, as quoted there. Publication 4801 says 14,834,
        # from a sample, which its own text says not to take for the actual amount.
        "https://taxfoundation.org/data/all/federal/"
        "who-pays-federal-income-taxes-tax-year-2023/",
        "irs_get_state_income",
        {"states": ["US"], "years": [2023], "items": ["agi"]},
        (
            Figure(
                "Adjusted gross income, 2023, $ billion",
                15_197,
                one("amount", 1e6, 0, state="US", year=2023, item="agi"),
                100,
                "that table leaves out dependents who filed and negative incomes",
            ),
        ),
        "many people do not file",
    ),
    WideQuestion(
        54,
        "How many people left Hawaii for other states between 2021 and 2022, "
        "according to the IRS?",
        IRS,
        "https://www.irs.gov/pub/irs-soi/2122inpublicmigdoc.docx",
        "irs_get_state_migration",
        {"states": ["Hawaii"], "years": [2022]},
        (
            Figure(
                "People on the tax returns that left",
                55_721,
                one("left.people", state="HI", period="2021-2022"),
            ),
        ),
        "The IRS counts people on tax returns filed two years in a row",
    ),
    WideQuestion(
        55,
        "How many banks failed in 2023?",
        FDIC,
        "FDIC, Bank Failures in Brief",
        "fdic_get_failures",
        {"start_year": 2023, "end_year": 2023},
        (Figure("Failures, 2023", 5, one("count", year=2023)),),
        "Say whether you count failures only",
    ),
    WideQuestion(
        56,
        "How much money did US banks make in the third quarter of 2026?",
        FDIC,
        QBP,
        "fdic_get_industry",
        {"start": "2026-Q3", "end": "2026-Q3"},
        (
            Figure(
                "Net income, $ billion",
                84.8,
                one("net_income", 1e6, 1, period="2026-Q3"),
                0.3,
                "banks correct their reports",
            ),
            Figure(
                "Banks and savings institutions",
                4_205,
                one("institutions", period="2026-Q3"),
                5,
                "banks correct their reports",
            ),
        ),
    ),
    WideQuestion(
        57,
        "How much did the federal government spend on contracts in fiscal year 2025?",
        USASPENDING,
        "https://www.gao.gov/blog/"
        "snapshot-government-wide-contracting-fy-2025-interactive-dashboard",
        "usaspending_get_awards",
        {"start_year": 2025, "end_year": 2025},
        (
            Figure(
                "Contracts, fiscal 2025, $ billion",
                793,
                one("contracts", 1e9, 0, period="FY2025"),
                16,
                "GAO says 'about', and agencies still correct the year",
            ),
        ),
        "These are obligations, not outlays",
    ),
    WideQuestion(
        58,
        "What is the poverty rate in the United States?",
        CENSUS,
        "https://www.census.gov/library/publications/2026/demo/p60-290.html",
        "census_get_report_table",
        {"report": "poverty", "table": 1, "row_contains": "Total"},
        (
            Figure(
                "Official rate, 2025, %",
                10.2,
                one("2025 | Below poverty | Percent", section="PEOPLE", label="Total"),
            ),
            Figure(
                "People in poverty, 2025, thousands",
                34_510,
                one("2025 | Below poverty | Number", section="PEOPLE", label="Total"),
            ),
        ),
        "never compare one with another",
    ),
    WideQuestion(
        59,
        "How long do Americans live on average?",
        CDC,
        DEATHS_2025,
        "cdc_get_life_expectancy",
        {"start": "2025", "end": "2025"},
        (
            Figure(
                "Life expectancy at birth, 2025",
                79.3,
                one("life_expectancy", year="2025", sex="Both sexes"),
            ),
        ),
        "Do not present it as how long someone alive today will live",
    ),
    WideQuestion(
        60,
        "What is the interest rate on a 30-year mortgage?",
        "Freddie Mac",
        "https://www.freddiemac.com/pmms",
    ),
    WideQuestion(
        61,
        "What is the federal minimum wage?",
        "Department of Labor",
        "https://www.dol.gov/agencies/whd/minimum-wage",
    ),
    WideQuestion(
        62,
        "How fast did the US economy grow last quarter?",
        BEA,
        "https://www.bea.gov/data/gdp/gross-domestic-product",
    ),
    WideQuestion(
        63,
        "How many people were deported last year?",
        DHS,
        "https://ohss.dhs.gov/topics/immigration/immigration-enforcement/"
        "annual-flow-report/fy-23-immigration-enforcement-actions-flow-report",
        "dhs_get_removals_and_returns",
        {},
        (
            Figure(
                "Removals, fiscal 2023",
                180_000,
                one("counts.removals", nationality="Total", period="FY2023"),
                5_000,
                "The report rounds to the nearest 10,000",
            ),
        ),
        "usually means removals",
    ),
    WideQuestion(
        64,
        "What was the hottest year on record in the United States?",
        NOAA,
        "https://www.noaa.gov/news/2024-was-nations-warmest-year-on-record",
        "noaa_get_climate",
        {"places": ["US"], "span": "year", "start_year": 1895, "end_year": 2025},
        (
            Figure(
                "Warmest year",
                "2024",
                one("period", place_id="US", span="year", rank_highest=1),
            ),
        ),
        "covers the 48 contiguous states",
    ),
    WideQuestion(
        65,
        "How hot was 2024 in the United States?",
        NOAA,
        "https://www.noaa.gov/news/2024-was-nations-warmest-year-on-record",
        "noaa_get_climate",
        {"places": ["US"], "span": "year", "start_year": 2024, "end_year": 2024},
        (
            Figure(
                "Average temperature, 2024, °F",
                55.5,
                one("value", 1, 1, place_id="US", span="year", period="2024"),
            ),
            Figure(
                "Above the average of 1901 to 2000, °F",
                3.5,
                one("departure", 1, 1, place_id="US", span="year", period="2024"),
            ),
        ),
        "covers the 48 contiguous states",
    ),
    WideQuestion(
        66,
        "How many American households struggle to afford food?",
        USDA,
        "https://www.ers.usda.gov/topics/food-nutrition-assistance/"
        "food-security-in-the-us/key-statistics-graphics",
        "ers_get_food_security",
        {"start_year": 2024, "end_year": 2024},
        (
            Figure(
                "Food insecure in 2024, %",
                13.7,
                one(
                    "food_insecure_percent", 1, 1, group="All households", period="2024"
                ),
            ),
            Figure(
                "With very low food security in 2024, %",
                5.4,
                one(
                    "very_low_food_security_percent",
                    1,
                    1,
                    group="All households",
                    period="2024",
                ),
            ),
        ),
        "2024 is the last year",
    ),
)
