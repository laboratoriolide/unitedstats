"""Curated map from everyday words to the calls that answer them.

A term matches whole words, singular or plural. tests/test_planner.py checks that
every tool named here exists and that this server can describe every series ID.
When a question is about states, `state_steps` replace `steps`, and the planner adds
the states it names to their arguments.
"""

import re
from collections.abc import Callable
from typing import Any, NamedTuple

from unitedstats.bls import search
from unitedstats.bls.series import BY_ID
from unitedstats.census import questions
from unitedstats.census.constants import ACS_FIRST_YEAR, REPORT_YEAR
from unitedstats.census.population import FIRST_YEAR as POPULATION_FIRST_YEAR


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


def _trade(question: str) -> tuple[PlanStep, ...]:
    arguments: dict[str, Any] = {"partners": questions.partners(question)}
    years = questions.years(question)
    if years:
        arguments |= {"start_year": years[0], "end_year": years[-1]}
    return (PlanStep("census_get_trade", "Goods trade by partner", arguments),)


def _acs(purpose: str, variables: list[str], question: str) -> PlanStep:
    arguments: dict[str, Any] = {
        "variables": variables,
        "geographies": questions.states(question) or ["United States"],
    }
    years = [y for y in questions.years(question) if y >= ACS_FIRST_YEAR]
    if years:
        arguments["years"] = years
    return PlanStep("census_get_acs", purpose, arguments)


def _household_income(question: str) -> tuple[PlanStep, ...]:
    if re.search(r"\b(gini|inequality)\b", question.lower()):
        purpose = "The Gini index, income shares and percentiles since 1967"
        return (PlanStep("census_get_report_table", purpose, {"table": 6}),)
    survey = _acs(
        "The median from the American Community Survey (ACS), with its margin of error",
        ["B19013_001"],
        question,
    )
    if questions.states(question):
        return (survey,)
    years = questions.years(question)
    # Table 1 holds the last two years, table 2 every year since 1967.
    history = any(year < REPORT_YEAR - 1 for year in years)
    report = PlanStep(
        "census_get_report_table",
        "The headline median, from the yearly income report",
        {"table": 2, "row_contains": "ALL RACES"}
        if history
        else {"table": 1, "row_contains": "All households"},
    )
    return (report, survey)


def _population(question: str) -> tuple[PlanStep, ...]:
    origins = questions.origins(question)
    if origins:
        return (_acs("People of that Hispanic origin", origins, question),)
    named = questions.counties(question)
    places = named or questions.states(question)
    arguments: dict[str, Any] = {"geographies": places or ["United States"]}
    ranking = None if named else questions.ranking(question)
    if ranking:
        by_county = re.search(r"\bcount(y|ies)\b", question.lower())
        group = "all counties" if by_county else "all states"
        arguments = {
            "geographies": [f"{group} in {state}" for state in places]
            if by_county and places
            else [group],
            **ranking,
        }
    years = [y for y in questions.years(question) if y >= POPULATION_FIRST_YEAR]
    if years:
        arguments["years"] = years[-1:] if ranking else years
    return (
        PlanStep(
            "census_get_population",
            "Population each July 1, with births, deaths and migration",
            arguments,
        ),
        PlanStep(
            "census_search_acs",
            "Only if the question is about a group: find its line first",
            {"query": " ".join(question.split())[:200]},
        ),
    )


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
        "Federal funds and overnight interest rates",
        (
            "interest rate",
            "federal funds",
            "fed funds",
            "fed rate",
            "policy rate",
            "target range",
            "rate cut",
            "rate hike",
            "cut rates",
            "raise rates",
            "raised rates",
            "monetary policy",
            "fomc",
            "effr",
            "obfr",
            "sofr",
            "bgcr",
            "tgcr",
            "repo rate",
            "overnight rate",
        ),
        (
            PlanStep(
                "nyfed_get_rates",
                "The effective federal funds rate with the Fed's target range, and SOFR",
                {"rates": ["EFFR", "SOFR"]},
            ),
            PlanStep(
                "nyfed_get_target_changes",
                "When the Fed raised or lowered its target, and the target now",
                {},
            ),
        ),
        (
            (
                "The target range is what the Fed sets. The effective rate (EFFR) is what "
                "banks paid each other that day. Say which one you give."
            ),
            (
                "The newest rate is for the business day before it was published. Give "
                "its date, and do not call it today's rate."
            ),
            (
                "Pass on the notice in provenance and the copyright line in the citation: "
                "the New York Fed requires both."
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
        "Trade in goods",
        ("trade", "export", "import", "trading partner"),
        (),
        (
            (
                "Balance is exports minus imports, seen from the United States: negative "
                "is a U.S. deficit. Say whose deficit it is."
            ),
            (
                "The newest year is usually incomplete. Do not give it as an annual "
                "figure or compare it with a full year."
            ),
            "Goods only, in current dollars, not seasonally adjusted.",
        ),
        _trade,
    ),
    Topic(
        "Household income",
        ("household income", "median income", "income inequality", "gini"),
        (),
        (
            (
                "The two medians come from different surveys and differ. Give both, name "
                "the survey beside each, and never mix them in one comparison."
            ),
            (
                "Compare years within one table of the income report, whose dollars are "
                "adjusted to one year. Each ACS year is in its own dollars."
            ),
        ),
        _household_income,
    ),
    Topic(
        "Population and origin",
        (
            "population",
            "births",
            "deaths",
            "migration",
            "people live",
            "demographic",
            "ancestry",
            "descent",
            "origin",
            "hispanic",
            "latino",
            "latina",
            "immigrant",
            "foreign-born",
            "diaspora",
            # "Dominican" alone is most often the Dominican Republic.
            *(name for name in questions.ORIGINS if name != "dominican"),
        ),
        (),
        (
            (
                "census_get_population is the official count between censuses, from "
                "2020 on, and has no margin of error. Take a change from one vintage: "
                "never subtract figures of two vintages, or of it and the ACS."
            ),
            (
                "ACS figures are survey estimates. Before saying one grew or fell, run "
                "calc_difference_test with both estimates and margins of error, and "
                "report the change only if it is significant."
            ),
            (
                "Hispanic origin is how people identify themselves, wherever they were "
                "born. It is not the number of immigrants from that country."
            ),
        ),
        _population,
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
            "rate on the debt",
            "rate on the national debt",
            "rate on the federal debt",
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
        "House prices",
        (
            "house price",
            "home price",
            "housing price",
            "price of a house",
            "price of a home",
            "price of houses",
            "price of homes",
            "home value",
            "house value",
            "housing market",
            "real estate",
            "hpi",
            "fhfa",
        ),
        (
            PlanStep(
                "fhfa_get_house_prices",
                "The monthly national index, FHFA's headline",
                {"places": ["USA"], "frequency": "monthly"},
            ),
            PlanStep(
                "fhfa_get_house_prices",
                "The quarterly index. In `places`, put the states or metros of the "
                "question; fhfa_search_places gives metro codes",
                {"places": ["USA"]},
            ),
            PlanStep(
                "fhfa_rank_house_prices",
                "Where prices rose the most. `order` lowest gives the opposite, and "
                "`level` metro ranks metros",
                {"level": "state"},
            ),
        ),
        (
            (
                "The index measures how prices changed, not what a house costs. It has "
                "no average or median price: do not turn it into dollars."
            ),
            (
                "Name the index. Purchase-only is the headline; all-transactions "
                "includes appraisals and is not seasonally adjusted, so the two differ."
            ),
        ),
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
        state_steps=(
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
        state_steps=(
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
        state_steps=(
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
        state_steps=(PRICE_LEVELS,),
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
        "The official poverty rate (census_search_acs finds the ACS poverty tables, "
        "which are a different measure)",
        ("poverty",),
        "Census Bureau",
        "https://www.census.gov/topics/income-poverty/poverty.html",
    ),
    Gap(
        "Trade in services",
        ("trade in services", "services trade", "services export", "services import"),
        "Bureau of Economic Analysis",
        "https://www.bea.gov/",
    ),
    Gap(
        "Tariff rates",
        ("tariff",),
        "U.S. International Trade Commission",
        "https://hts.usitc.gov/",
    ),
    Gap(
        "Mortgage rates",
        ("mortgage",),
        "Freddie Mac",
        "https://www.freddiemac.com/pmms",
    ),
    Gap(
        "The bank prime rate and the discount rate",
        ("prime rate", "discount rate"),
        "Federal Reserve Board",
        "https://www.federalreserve.gov/releases/h15/",
    ),
)
