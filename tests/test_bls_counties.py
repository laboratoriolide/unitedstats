"""Jobs, wages and unemployment by county: the IDs, how words find them, and how plans use them."""

import asyncio

import pytest

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bls import checks, client
from unitedstats.bls.catalogue import SECTORS, describe
from unitedstats.bls.counties import COUNTIES
from unitedstats.bls.tools import bls_search_series
from unitedstats.core import cache
from unitedstats.planner.tools import plan_query

HARRIS_JOBS, HARRIS_WAGE = "ENU4820110010", "ENU4820140010"


def ids(query):
    return [m.series_id for m in bls_search_series(query).matches]


# Every ID here had data in the replies of the BLS API of 2026-12-25.
@pytest.mark.parametrize(
    "series_id, title, units",
    [
        (HARRIS_JOBS, "Jobs, Harris County, Texas", "Jobs"),
        (
            "ENU482011051013",
            "Jobs, private manufacturing, Harris County, Texas",
            "Jobs",
        ),
        (
            "ENU4820130010",
            "Total wages paid, Harris County, Texas",
            "Thousands of dollars",
        ),
        (
            "ENU3606140010",
            "Average weekly wage, New York County, New York",
            "Dollars per week",
        ),
        (
            "ENU0911010010",
            "Jobs, Capitol Planning Region, Connecticut",
            "Jobs",
        ),
        ("ENU2451010010", "Jobs, Baltimore city, Maryland", "Jobs"),
        ("ENU1100110010", "Jobs, District of Columbia", "Jobs"),
        ("ENUUS00050010", "Average annual pay, United States", "Dollars per year"),
    ],
)
def test_describe(series_id, title, units):
    series = describe(series_id)
    assert (series.title, series.units) == (title, units)
    assert series.seasonally_adjusted is False


@pytest.mark.parametrize(
    "series_id",
    [
        "ENU4899910010",  # not in any one county
        "ENU1500510010",  # Kalawao County, which BLS does not have
        "ENUC264210010",  # a metropolitan area
        "ENU48000105722",  # an industry that only states have
        "ENU4820160010",  # no such measure
        "ENU4820111010",  # a size of employer
    ],
)
def test_no_title_rather_than_a_wrong_one(series_id):
    assert describe(series_id) is None


def test_county_list():
    assert len(COUNTIES) == 3228 and len(SECTORS) == 18
    assert all(len(code) == 5 and name for code, name in COUNTIES.items())


@pytest.mark.parametrize(
    "query, expected",
    [
        ("How many jobs are there in Harris County, Texas?", [HARRIS_JOBS]),
        ("average wage in Cook County, IL", ["ENU1703140010"]),
        ("Harris County, Texas", [HARRIS_JOBS, HARRIS_WAGE]),
        ("How many people work in LA County?", ["ENU0603710010"]),
        ("salaries in Doña Ana County, New Mexico", ["ENU3501350010"]),
        ("salaries in Dona Ana County, New Mexico", ["ENU3501350010"]),
        ("businesses in Orleans Parish, Louisiana", ["ENU2207120010"]),
        ("jobs in Baltimore city, Maryland", ["ENU2451010010"]),
        ("jobs in Baltimore County, Maryland", ["ENU2400510010"]),
        ("jobs in Fairfax city, Virginia", ["ENU5160010010"]),
        ("jobs in the Capitol Planning Region", ["ENU0911010010"]),
        ("total wages paid in Harris County, Texas", ["ENU4820130010"]),
        ("manufacturing jobs in Wayne County, Michigan", ["ENU261631051013"]),
        ("private construction jobs in Clark County, Nevada", ["ENU320031051012"]),
        ("private sector pay in Fulton County, Georgia", ["ENU1312140510"]),
        # The county is not one of the cooks, nor of the state's own figures.
        ("jobs in Cook County, Illinois", ["ENU1703110010"]),
        ("wages in Harris and Dallas counties, Texas", [HARRIS_WAGE, "ENU4811340010"]),
        (
            "wages in Harris County, Texas against the state and the nation",
            [HARRIS_WAGE, "ENU4800040010", "ENUUS00040010"],
        ),
    ],
)
def test_search(query, expected):
    assert ids(query) == expected


def test_every_industry():
    found = ids("jobs by industry in King County, Washington")
    assert "ENU530331051022" in found and "ENU5303310110" in found
    assert len(found) == 14 and all(describe(name) for name in found)


@pytest.mark.parametrize(
    "query, note",
    [
        ("retail jobs in Harris County, Texas", "retail is inside private trade"),
        ("jobs in Hartford County, Connecticut", "nine planning regions from 2024"),
        ("jobs in Harris County, Texas", "not seasonally adjusted"),
        ("jobs in Washington County", "No single county fits Washington County"),
        ("jobs in Harris County, Ohio", "No single county fits Harris County, Ohio"),
        ("Which county has the highest wages?", "cannot rank the counties"),
        ("what do nurses earn in Harris County, Texas", "no wages by occupation"),
    ],
)
def test_notes(query, note):
    assert note in " ".join(bls_search_series(query).notes)


@pytest.mark.parametrize(
    "query",
    [
        "what do nurses earn in Harris County, Texas",
        "jobs in Washington County",
        "Which county has the most jobs?",
        "how many jobs in Texas",
    ],
)
def test_no_county_series(query):
    assert not [name for name in ids(query) if name.startswith("ENU")]


@pytest.mark.parametrize(
    "question, topic, series, years",
    [
        ("How many jobs are in Harris County, Texas?", "Payroll", [HARRIS_JOBS], {}),
        (
            "What was the average wage in Cook County, Illinois in 2024?",
            "Wages",
            ["ENU1703140010"],
            {"start_year": 2023, "end_year": 2024},
        ),
        (
            "How many businesses are in King County, Washington?",
            "Payroll",
            ["ENU5303320010"],
            {},
        ),
        (
            "How many federal employees work in Fairfax County, Virginia?",
            "Payroll",
            ["ENU5105910110"],
            {},
        ),
    ],
)
def test_plan_gives_the_county_and_not_the_nation(question, topic, series, years):
    plan = plan_query(question)
    assert plan.topics[0].label.startswith(topic)
    assert [step.arguments for step in plan.topics[0].steps] == [
        {"series_ids": series} | years
    ]
    guidance = " ".join(plan.guidance)
    assert "Quarterly Census" in guidance
    assert "not for the counties" not in guidance


@pytest.mark.parametrize(
    "question, reason",
    [
        ("Which county has the highest wages?", "cannot rank the counties"),
        ("How many jobs are in Washington County?", "No single county"),
        ("What do nurses earn in Harris County, Texas?", "wages by occupation"),
    ],
)
def test_plan_says_why_there_is_no_county(question, reason):
    guidance = " ".join(plan_query(question).guidance)
    assert reason in guidance and "not for the counties of the question" in guidance


def test_question_without_counties_is_planned_as_before():
    plan = plan_query("How many jobs did the economy add last month?")
    assert plan.topics[0].steps[0].arguments == {"series_ids": ["CES0000000001"]}
    assert "count" not in " ".join(plan.guidance).replace("counts", "")


@pytest.mark.parametrize(
    "series_id, yearly, place",
    [
        (HARRIS_JOBS, "average", "Harris County, Texas"),
        ("ENU4820120010", "average", "Harris County, Texas"),
        ("ENU4820130010", "sum", "Harris County, Texas"),
        (HARRIS_WAGE, "unknown", "Harris County, Texas"),
        ("ENU4800040010", "unknown", "Texas"),
        ("ENUUS00040010", "unknown", "United States"),
    ],
)
def test_checks_know_the_series(series_id, yearly, place):
    assert checks.yearly(series_id) == yearly
    assert checks.place(series_id) == place
    # BLS adjusts none of them, so there is no other one to suggest.
    assert checks._adjusted_twin(series_id) is None


@pytest.fixture
def bls(monkeypatch):
    """Replies in the shape of 2026-12-25. The last quarter is made up as withheld."""
    cache.clear()
    monkeypatch.delenv("BLS_API_KEY", raising=False)
    preliminary = {"code": "P", "text": "Preliminary."}
    withheld = {"code": "ND", "text": "Not Disclosable -- data do not meet BLS..."}
    rows = [
        ("2026", "Q02", "1689", [preliminary]),
        ("2026", "Q01", "-", [withheld, preliminary]),
        ("2025", "Q04", "1802", [{}]),
        ("2025", "Q02", "1630", [{}]),
    ]
    data = [{"year": y, "period": p, "value": v, "footnotes": f} for y, p, v, f in rows]

    async def post(url, body):
        series = [{"seriesID": name, "data": data} for name in body["seriesid"]]
        return {
            "status": "REQUEST_SUCCEEDED",
            "message": [],
            "Results": {"series": series},
        }

    monkeypatch.setattr(client, "post_json", post)


def test_withheld_value(bls):
    series = asyncio.run(client.get_series([HARRIS_WAGE])).series[0]
    assert [o.period for o in series.observations][:2] == ["2026-Q2", "2026-Q1"]
    assert series.observations[1].value is None
    assert "Not Disclosable" in series.observations[1].footnotes[0]
    assert "Harris County, Texas, not seasonally adjusted" in series.citation


def figure(value, period, place):
    return CitedFigure(
        series_id=HARRIS_WAGE,
        value=value,
        unit="dollars",
        period=period,
        geography=place,
    )


def test_check_answer(bls):
    result = asyncio.run(
        check_answer(
            "What is the average weekly wage in Harris County, Texas?",
            [
                figure("1,689", "2026-Q2", "Harris County, Texas"),
                figure("1,869", "2026-Q2", "Harris County, Texas"),
                figure("1,689", "2026-Q2", "Dallas County, Texas"),
            ],
        )
    )
    assert result.confirmed == [0]
    assert [(p.figure, p.check) for p in result.problems] == [
        (1, "value"),
        (2, "geography"),
    ]


def test_check_answer_sees_the_question_is_of_another_county(bls):
    result = asyncio.run(
        check_answer(
            "What is the average weekly wage in Dallas County, Texas?",
            [figure("1,689", "2026-Q2", None)],
        )
    )
    assert [p.check for p in result.problems] == ["geography"]


HARRIS_RATE = "LAUCN482010000000003"


# Of these, the first four had data in the replies of 2026-12-25.
@pytest.mark.parametrize(
    "series_id, title",
    [
        (HARRIS_RATE, "Unemployment rate, Harris County, Texas"),
        ("LAUCN482010000000006", "Labor force, Harris County, Texas"),
        (
            "LAUCN091100000000003",
            "Unemployment rate, Capitol Planning Region, Connecticut",
        ),
        ("LAUCN110010000000003", "Unemployment rate, District of Columbia"),
        ("LAUCN090030000000003", None),  # a former county of Connecticut
        ("LAUCN482010000000007", None),  # an employment-population ratio
        ("LAUCN150050000000003", None),  # Kalawao County
    ],
)
def test_describe_unemployment(series_id, title):
    series = describe(series_id)
    assert (series and series.title) == title
    if series:
        assert series.seasonally_adjusted is False
        assert checks._adjusted_twin(series_id) is None
        assert checks.place(series_id) == title.split(", ", 1)[1]
        assert checks.yearly(series_id) == "average"


@pytest.mark.parametrize(
    "query, expected",
    [
        ("unemployment rate in Harris County, Texas", [HARRIS_RATE]),
        (
            "How many unemployed workers in Harris County, Texas?",
            [HARRIS_RATE[:-1] + "4"],
        ),
        ("labor force of Harris County, Texas", [HARRIS_RATE[:-1] + "6"]),
        ("jobless rate in Baltimore city, Maryland", ["LAUCN245100000000003"]),
        (
            "unemployment in Harris County, Texas against the state and the nation",
            [HARRIS_RATE, "LAUST480000000000003", "LNU04000000"],
        ),
        (
            "unemployment and jobs in Harris County, Texas",
            [HARRIS_RATE, HARRIS_JOBS],
        ),
        ("unemployment in the Capitol Planning Region", ["LAUCN091100000000003"]),
    ],
)
def test_search_unemployment(query, expected):
    assert ids(query) == expected


@pytest.mark.parametrize(
    "query, note",
    [
        ("unemployment in Harris County, Texas", "October 2025 has no figure"),
        ("unemployment in Hartford County, Connecticut", "by planning region"),
        ("Which county has the highest unemployment rate?", "bls.gov/lau"),
        ("unemployment in Washington County", "No single county"),
        ("labor force participation in Cook County, Illinois", "no participation rate"),
        ("unemployment claims in Cook County, Illinois", "Department of Labor"),
    ],
)
def test_unemployment_notes(query, note):
    result = bls_search_series(query)
    assert note in " ".join(result.notes)
    if "October" not in note:
        assert not [m for m in result.matches if "LAUCN" in m.series_id]


def test_each_topic_plans_its_own_county_series():
    plan = plan_query("Unemployment and wages in Harris County, Texas in 2025")
    planned = {t.label.split()[0]: t.steps for t in plan.topics}
    for topic, series_id in (("Unemployment", HARRIS_RATE), ("Wages", HARRIS_WAGE)):
        (step,) = planned[topic]
        assert step.arguments == {
            "series_ids": [series_id],
            "start_year": 2024,
            "end_year": 2025,
        }
    assert "not for the counties" not in " ".join(plan.guidance)


def test_a_topic_without_the_county_says_so_next_to_one_with_it():
    plan = plan_query("Unemployment and nurse wages in Harris County, Texas")
    guidance = " ".join(plan.guidance)
    assert "steps of Wages and hours are not for the counties" in guidance
