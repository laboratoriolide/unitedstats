"""The benchmark questions against saved BLS replies, so CI needs no network."""

import asyncio
from datetime import date

import pytest

from benchmark.fresh import FIRST, SECOND, fault
from benchmark.questions import QUESTIONS, percent_change
from benchmark.run import (
    compare,
    is_plan_check,
    judge,
    question_status,
    run,
    run_wide,
    saved_replies,
)
from benchmark.wide import QUESTIONS as WIDE
from benchmark.wide import Figure, one, rows
from unitedstats.bls import client
from unitedstats.calc.tools import calc_difference_test
from unitedstats.planner.tools import plan_query


@pytest.mark.parametrize("question", QUESTIONS, ids=lambda q: f"question-{q.number}")
def test_question(question):
    with saved_replies():
        outcomes = asyncio.run(run((question,)))
    assert question_status(outcomes) != "FAIL", outcomes


def test_every_check_is_computed_or_says_what_it_waits_for():
    for check in (check for q in QUESTIONS for check in q.checks):
        assert (check.compute is None) == bool(check.waiting_for), check.label


def test_a_wrong_figure_fails_until_the_agency_revises_it():
    check = QUESTIONS[0].checks[0]
    values = {("LNS14000000", "2026-11"): 4.1}
    assert compare(check, values, None)[0] == "FAIL"
    assert compare(check, values, date(2027, 1, 7))[0] == "FAIL"
    assert compare(check, values, date(2027, 1, 8))[0] == "REVISED"


# 3.8 is the rate without seasonal adjustment, the usual mistake.
@pytest.mark.parametrize("value", [3.8, 4.3, 0, None])
def test_a_revision_does_not_excuse_any_figure(value):
    check = QUESTIONS[0].checks[0]
    values = {("LNS14000000", "2026-11"): value}
    assert compare(check, values, date(2027, 1, 8))[0] == "FAIL"
    assert compare(check, {}, date(2027, 1, 8))[0] == "FAIL"


def test_a_revised_figure_of_the_later_questions_has_a_limit():
    figure = Figure(
        "", 7.7, one("value"), revised_on=date(2027, 1, 8), largest_revision=0.5
    )
    for value, status in ((7.9, "REVISED"), (3.3, "FAIL"), ("7.9", "FAIL")):
        assert judge(figure, [{"value": value}], date(2027, 1, 8))[0] == status
    assert judge(figure, [{"value": None}], date(2027, 1, 8)) is None


def test_every_figure_that_can_be_revised_has_a_limit():
    figures = [f for q in WIDE for f in q.figures]
    for check in [*(c for q in QUESTIONS for c in q.checks), *figures]:
        assert bool(check.revised_on) == (check.largest_revision > 0), check.label


def test_a_series_that_never_arrived_is_not_an_unpublished_figure():
    check = QUESTIONS[3].checks[0]
    assert compare(check, {}, None)[0] == "FAIL"
    assert compare(check, {("CUUR0000SA0", "2026-10"): 337.4}, None)[0] == "PASS"


def test_the_usual_mistake_in_question_3_gives_another_figure():
    """The unadjusted index for the month gives -0.4, so the check can tell."""
    with saved_replies():
        result = asyncio.run(client.get_series(["CUUR0000SA0"], 2025, 2026))
    values = QUESTIONS[2].read([result.model_dump()])
    assert percent_change("CUUR0000SA0", "2026-11", "2026-10")(values) == -0.4


def test_a_real_rise_would_change_the_answer_to_question_10():
    question = QUESTIONS[9]
    row = {"variable": "B03001_021", "margin_of_error": 10_000}
    values = question.read(
        [
            {
                "observations": [
                    {**row, "period": "2024", "estimate": 1_000_000},
                    {**row, "period": "2025", "estimate": 1_100_000},
                ]
            }
        ]
    )
    assert question.follow_up is not None
    assert calc_difference_test(**question.follow_up[1](values)).significant


# Questions whose plan is wrong today: plan_query misses the topic, the warning or the
# agency that has the data. A question that starts to pass does not fail the test: take
# its number out then.
KNOWN_PLAN_FAILURES: set[int] = set()


def test_the_plans_of_the_later_questions():
    outcomes = asyncio.run(run_wide(WIDE, fetch=False))
    assert all(map(is_plan_check, outcomes))
    failed = {o.question.number for o in outcomes if o.status == "FAIL"}
    assert failed <= KNOWN_PLAN_FAILURES


# Prices of one product are not among the series the planner knows, and "corn growers"
# are not farmers to it.
KNOWN_FRESH_FAILURES = {
    "Did used cars get cheaper?",
    "How much do corn growers sell?",
    "¿Cuánto cuesta la gasolina más que hace un año?",
}


def test_the_plans_of_the_fresh_questions():
    asked = (*FIRST, *SECOND)
    failed = {q.text for q in asked if fault(q, plan_query(q.text).model_dump())}
    assert failed <= KNOWN_FRESH_FAILURES


def test_the_later_questions_are_complete():
    assert [q.number for q in WIDE] == list(range(11, 11 + len(WIDE)))
    for question in WIDE:
        assert bool(question.tool) == bool(question.figures), question.number
        for figure in question.figures:
            assert bool(figure.tolerance) == bool(figure.why), figure.label


def test_a_figure_is_right_wrong_or_missing():
    reply = {"units": "$", "rows": [{"state": "HI", "left": {"people": 5}}]}
    find = one("left.people", state="HI")
    assert judge(Figure("", 5, find), rows(reply), None) == ("PASS", "5.0")
    wrong = judge(Figure("", 6, find), rows(reply), None)
    assert wrong is not None and wrong[0] == "FAIL"
    assert judge(Figure("", 5, one("people", state="HI")), rows(reply), None) is None


def test_two_different_values_are_no_answer():
    reply = {"rows": [{"year": 2025, "rate": 1.0}, {"year": 2025, "rate": 2.0}]}
    assert judge(Figure("", 1.0, one("rate", year=2025)), rows(reply), None) is None
