"""Figures that look right and are not, and the reverse. One section for each trap."""

import pytest
from test_answer_check import DATA, bls, check, kinds, monthly, one  # noqa: F401

RATE, JOBS, CPI = "LNS14000000", "CES0000000001", "CUUR0000SA0"
TEXAS, DC = "LASST480000000000003", "LASST110000000000003"
STATE_JOBS, TEENS = "SMS48000000000000001", "LNS14000006"
HIRES, OPENINGS = "JTS000000000000000HIL", "JTS000000000000000JOL"
HIRES_RATE, PRODUCTIVITY = "JTS000000000000000HIR", "PRS85006092"
WAGES, HOUSTON = "CES0500000003", "LAUMT482642000000003"
NOVEMBER = "What was the unemployment rate in November 2026?"


@pytest.fixture(autouse=True)
def more_series(bls, monkeypatch):  # noqa: F811
    more = {
        TEENS: {"2026-11": 7.5},
        TEXAS: {"2026-11": 4.1},
        DC: {"2026-11": 6.1},
        HOUSTON: {"2026-11": 4.4},
        WAGES: {"2026-11": 37.12, "2026-10": 37.0},
        HIRES: monthly(2025, [5400] * 12),
        OPENINGS: monthly(2025, [7200] * 12),
        HIRES_RATE: monthly(2025, [3.4] * 12),
        PRODUCTIVITY: monthly(2025, [2.0] * 12),
        # The averages grow by 1,310 thousand, the Decembers by 460 thousand.
        JOBS: DATA[JOBS]
        | monthly(2024, [157000 + 180 * m for m in range(12)])
        | monthly(2025, [159000 + 40 * m for m in range(12)]),
        CPI: DATA[CPI] | monthly(2022, [288.2] * 12) | monthly(2023, [300] * 12),
    }
    for series_id, values in more.items():
        monkeypatch.setitem(DATA, series_id, values)


def notes(result):
    return " ".join(n.note for n in result.notes)


def matched(result):
    return " ".join(n.note for n in result.matched)


# Units


@pytest.mark.parametrize(
    "series_id, value, measure, unit, fix",
    [
        (RATE, "-0.2", "change", "percent", "-0.2 percentage points, or -4.8 percent"),
        (RATE, "-4.8", "percent_change", "percentage points", "-4.8 percent, or -0.2"),
        (CPI, "12.0", "change_12_months", "percent", "12 index points, or 3.7 percent"),
    ],
)
def test_percent_is_not_percentage_points(series_id, value, measure, unit, fix):
    result = one(series_id, value, measure=measure, unit=unit)
    assert kinds(result) == ["unit"] and not result.confirmed
    assert fix in result.problems[0].fix


@pytest.mark.parametrize(
    "series_id, value, unit, measure",
    [
        (RATE, "-20", "basis points", "change"),
        (RATE, "400", "basis points", "level"),
        (WAGES, "12", "cents", "change"),
        (JOBS, "159.5", "mn jobs", "level"),
        (JOBS, "0.1595", "bn jobs", "level"),
        (JOBS, "0.00016", "trn jobs", "level"),
        (JOBS, "0.00016", "tn jobs", "level"),
        (CPI, "12.0", "index points", "change_12_months"),
        (CPI, "3.7", "per cent", "percent_change_12_months"),
    ],
)
def test_units_that_are_read(series_id, value, unit, measure):
    result = one(series_id, value, unit=unit, measure=measure)
    assert result.confirmed == [0], result


# Yearly figures


@pytest.mark.parametrize("value", ["4", "4.0", "6", "5.0"])
def test_a_yearly_average_allows_only_a_last_digit(value):
    result = one(RATE, value, period="2021", question="In 2021?")
    assert kinds(result) == ["value"] and "5.36" in result.problems[0].problem
    # It is ours, so it is not called published.
    assert "published" not in result.problems[0].problem


def test_a_last_digit_may_differ_from_our_average():
    result = one(RATE, "5.3", period="2021", question="In 2021?")
    assert result.confirmed == [0] and "last digit" in notes(result)
    inflation = {"measure": "percent_change_12_months", "unit": "percent"}
    whole = one(CPI, "3", period="2023", question="In 2023?", **inflation)
    assert kinds(whole) == ["value"] and "4.1%" in whole.problems[0].problem
    assert one(CPI, "4", period="2023", question="?2023", **inflation).confirmed == [0]


@pytest.mark.parametrize(
    "series_id, right, wrong",
    [
        # BLS adds up the months of flows, and averages openings and rates.
        (HIRES, "64.8", "5.4"),
        (HIRES.replace("HI", "TS"), "64.8", "5.4"),
        (HIRES.replace("HI", "QU"), "64.8", "5.4"),
        (HIRES.replace("HI", "LD"), "64.8", "5.4"),
        (HIRES.replace("HI", "OS"), "64.8", "5.4"),
        (OPENINGS, "7.2", "86.4"),
    ],
)
def test_years_of_job_turnover(series_id, right, wrong, monkeypatch):
    if series_id not in DATA:
        monkeypatch.setitem(DATA, series_id, DATA[HIRES])
    year = {"period": "2025", "question": "In 2025?", "unit": "million"}
    result = one(series_id, right, **year)
    assert result.confirmed == [0], result
    assert "the source's own figure for the year was not read" in notes(result)
    assert not one(series_id, wrong, **year).confirmed


def test_years_that_months_do_not_give():
    rate = one(HIRES_RATE, "3.4", period="2025", question="In 2025?")
    assert rate.confirmed == [0] and "Our average" in notes(rate)
    growth = one(PRODUCTIVITY, "2.0", period="2025", question="In 2025?")
    assert not growth.confirmed and not growth.problems
    assert "no yearly figure" in growth.not_checked[0].note


def test_a_year_of_change_may_run_from_december_to_december():
    question = "How many jobs were added in 2025?"
    year = {"period": "2025", "measure": "change", "question": question}
    december = one(JOBS, "460,000", **year)
    assert december.confirmed == [0]
    assert "from the end of 2024 to the end of 2025" in notes(december)
    average = one(JOBS, "1,230,000", **year)
    assert average.confirmed == [0] and "Our average" in notes(average)
    assert kinds(one(JOBS, "900,000", **year)) == ["value"]


# Series this server cannot describe


def test_a_series_without_a_title_says_what_was_not_compared():
    jobs = one(STATE_JOBS, "14,300.5", unit="jobs")
    assert jobs.confirmed == [0]
    for text in (
        "what the series measures",
        "its unit",
        "14,300.5",
        "confirm the scale",
    ):
        assert text in notes(jobs)
    assert matched(jobs) == f"{STATE_JOBS}; Texas; seasonally adjusted"
    teens = one(TEENS, "7.5", question=NOVEMBER, unit="percent")
    assert "Confirm that this is the series the question asks about" in notes(teens)
    assert TEENS in matched(teens) and "Unemployment" not in matched(teens)


def test_every_confirmed_figure_names_its_series():
    result = one(RATE, "4.0", question=NOVEMBER, seasonally_adjusted=True)
    assert "nemployment rate" in matched(result) and RATE in matched(result)
    assert not result.notes
    assert not one(RATE, "3.0").matched


def test_place_and_adjustment_are_read_from_the_id(monkeypatch):
    assert kinds(one(STATE_JOBS, "14,300.5", geography="Ohio")) == ["geography"]
    wrong = one(STATE_JOBS, "14,300.5", seasonally_adjusted=False)
    assert kinds(wrong) == ["seasonal_adjustment"]
    monkeypatch.setitem(DATA, "CUUR0200SA0", {"2026-11": 310.0})
    midwest = one("CUUR0200SA0", "310.0", geography="Midwest")
    assert midwest.confirmed == [0] and "not seasonally adjusted" in matched(midwest)
    assert kinds(one("CUUR0200SA0", "310.0", geography="U.S.")) == ["geography"]


def test_an_area_known_only_by_its_code():
    # The ID says Texas, but not which part of it.
    houston = one(HOUSTON, "4.4", geography="Houston, Texas")
    assert not houston.confirmed and "an area of Texas" in houston.not_checked[0].note
    assert kinds(one(HOUSTON, "4.4", geography="Texas")) == ["geography"]
    assert kinds(one(HOUSTON, "4.4", geography="Columbus, Ohio")) == ["geography"]
    asked = one(HOUSTON, "4.4", question="Unemployment in Texas in November 2026?")
    assert "an area of Texas" in notes(asked)


# Places


@pytest.mark.parametrize(
    "series_id, value, geography",
    [
        (RATE, "4.0", "NYC"),
        (RATE, "4.0", "Los Angeles"),
        (RATE, "4.0", "CA"),
        (RATE, "4.0", "Calif."),
        (TEXAS, "4.1", "NYC"),
        (TEXAS, "4.1", "the United States"),
        (TEXAS, "4.1", "national"),
        (TEXAS, "4.1", "nationwide"),
        (TEXAS, "4.1", "Harris County, Texas"),
        (TEXAS, "4.1", "Houston, TX"),
        (TEXAS, "4.1", "Texas metro areas"),
    ],
)
def test_another_place_is_a_problem(series_id, value, geography):
    assert kinds(one(series_id, value, geography=geography)) == ["geography"]


@pytest.mark.parametrize(
    "series_id, value, geography",
    [
        (RATE, "4.0", "the United States"),
        (RATE, "4.0", "nationwide"),
        (RATE, "4.0", "U.S."),
        (TEXAS, "4.1", "TX"),
        (TEXAS, "4.1", "Tex."),
        (TEXAS, "4.1", "State of Texas"),
        (DC, "6.1", "Washington, D.C."),
        (DC, "6.1", "Washington DC"),
    ],
)
def test_other_names_of_the_same_place(series_id, value, geography):
    assert one(series_id, value, geography=geography).confirmed == [0]


def test_places_in_the_question():
    november = "in November 2026?"
    for words in (
        "National unemployment",
        "Unemployment nationwide",
        "U.S. unemployment",
    ):
        assert kinds(one(TEXAS, "4.1", question=f"{words} {november}")) == ["geography"]
    capital = f"Unemployment in Washington, D.C. {november}"
    assert one(DC, "6.1", question=capital).confirmed == [0]
    fed = f"The New York Fed's SOFR and unemployment {november}"
    assert one(RATE, "4.0", question=fed).confirmed == [0]


def test_a_state_and_the_nation_can_be_compared():
    result = check(
        "How does unemployment in Texas compare with the country in November 2026?",
        {"series_id": TEXAS, "value": "4.1", "period": "2026-11"},
        {"series_id": RATE, "value": "4.0", "period": "2026-11"},
    )
    assert result.confirmed == [0, 1]


# Periods


@pytest.mark.parametrize(
    "question, value, period",
    [
        (NOVEMBER, "4.2", "2026-10"),
        (NOVEMBER, "4.4", "2026-03"),
        ("How high was unemployment in Nov. 2026?", "4.2", "2026-10"),
        ("What did BLS report for October 2026?", "4.0", "2026-11"),
    ],
)
def test_another_month_than_the_one_asked(question, value, period):
    result = one(RATE, value, period=period, question=question)
    assert (
        kinds(result) == ["period"]
        and "question asks for" in result.problems[0].problem
    )


@pytest.mark.parametrize("word", ["latest", "current", "most recent"])
def test_latest_asks_for_the_newest_even_next_to_a_year(word):
    question = f"What is the {word} unemployment rate in 2026?"
    old = one(RATE, "4.4", period="2026-03", question=question)
    assert kinds(old) == ["newer_period"]
    assert one(RATE, "4.0", question=question).confirmed == [0]


@pytest.mark.parametrize(
    "question",
    [
        "What is the highest unemployment rate since the pandemic began?",
        "When did unemployment peak?",
        "What is the record for unemployment?",
        "Was unemployment in November 2026 the lowest since 2020?",
    ],
)
def test_records_may_be_old(question):
    assert one(RATE, "14.8", period="2020-04", question=question).confirmed == [0]


def test_a_release_month_is_not_the_reference_month():
    question = "What unemployment rate was released in November 2026?"
    assert one(RATE, "4.2", period="2026-10", question=question).confirmed == [0]
    assert not one(RATE, "4.4", period="2026-03", question=question).confirmed


# First releases


@pytest.mark.parametrize("value", ["4.6", "4.5"])
@pytest.mark.parametrize(
    "question",
    [
        "What did BLS first report for November 2025?",
        "What was the initial estimate for November 2025?",
        "What was unemployment in November 2025 before it was revised?",
    ],
)
def test_a_first_release_is_not_replaced_by_the_current_figure(question, value):
    result = one(RATE, value, period="2025-11", question=question)
    assert not result.problems and not result.confirmed
    assert "us_get_vintage" in result.not_checked[0].note


def test_other_problems_of_a_first_release_are_reported():
    question = "What did BLS first report for November 2025?"
    texas = one(RATE, "4.6", period="2025-11", question=question, geography="Texas")
    assert kinds(texas) == ["geography"]
    # "First" alone does not ask for one.
    quarter = "Was the rate reported in the first quarter of 2026 or November 2025?"
    assert kinds(one(RATE, "4.6", period="2025-11", question=quarter)) == ["value"]
