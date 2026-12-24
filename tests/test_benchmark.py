"""The benchmark questions against saved BLS replies, so CI needs no network."""

import asyncio
from datetime import date

import pytest

from benchmark.questions import QUESTIONS, percent_change
from benchmark.run import compare, question_status, run, saved_replies
from unitedstats.bls import client
from unitedstats.calc.tools import calc_difference_test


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
