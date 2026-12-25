"""Offline tests: the BLS reader is real, and its API reply is made up here."""

import asyncio

import pytest
from fastmcp import Client
from pydantic import ValidationError

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bls import checks, client
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamUnavailable
from unitedstats.server import mcp


def monthly(year, values):
    return {f"{year}-{m:02d}": v for m, v in enumerate(values, 1)}


# The values behind the benchmark questions in the scope document, rounded so that
# they give its answers. None is a period BLS lists without a value.
DATA = {
    "LNS14000000": {
        "2026-11": 4.0,
        "2026-10": 4.2,
        "2026-03": 4.4,
        "2025-11": 4.5,
        "2020-04": 14.8,
        # They average 5.36.
        **monthly(2021, [6.4, 6.2, 6.1, 6.1, 5.8, 5.9, 5.4, 5.1, 4.7, 4.5, 4.2, 3.9]),
    },
    "LNU04000000": {"2026-11": 3.8},
    "CES0000000001": {"2026-11": 159543, "2026-09": 159503, "2026-08": 159500},
    "CUSR0000SA0": {"2026-11": 335.665, "2026-10": 336.001},
    "CUUR0000SA0": {
        "2026-11": 336.0,
        "2026-10": 337.349,
        "2025-11": 324.0,
        "2025-10": None,
    },
    "SMS48000000000000001": {"2026-11": 14300.5},
    "LNS11300000": {f"2025-{m:02d}": 62.0 + m / 10 for m in range(1, 13)},
}


@pytest.fixture(autouse=True)
def bls(monkeypatch):
    cache.clear()
    monkeypatch.delenv("BLS_API_KEY", raising=False)
    calls = []

    async def post(url, body):
        calls.append(body)
        first, last = int(body["startyear"]), int(body["endyear"])
        series = [
            {
                "seriesID": s,
                "data": [
                    {
                        "year": period[:4],
                        "period": f"M{period[5:]}",
                        "value": "-" if value is None else str(value),
                        "footnotes": [{"text": "Data unavailable"}]
                        if value is None
                        else [{}],
                    }
                    for period, value in DATA.get(s, {}).items()
                    if first <= int(period[:4]) <= last
                ],
            }
            for s in body["seriesid"]
        ]
        return {"status": "REQUEST_SUCCEEDED", "Results": {"series": series}}

    monkeypatch.setattr(client, "post_json", post)
    return calls


def check(question, *figures):
    cited = [CitedFigure(**f) for f in figures]
    return asyncio.run(check_answer(question, cited))


def one(series_id, value, period="2026-11", question="In 2026?", **more):
    figure = {"series_id": series_id, "value": value, "period": period, **more}
    return check(question, figure)


def kinds(result):
    return [p.check for p in result.problems]


@pytest.mark.parametrize(
    "series_id, value, more",
    [
        ("LNS14000000", "4.0", {"unit": "percent", "seasonally_adjusted": True}),
        ("lns14000000", "4.0%", {}),
        ("CES0000000001", "159,543,000", {"unit": "jobs"}),
        ("CES0000000001", "159.5", {"unit": "million jobs"}),
        ("CES0000000001", 159543, {"unit": "thousands of persons"}),
        ("CES0000000001", "3,000", {"period": "2026-09", "measure": "change"}),
        ("CUSR0000SA0", "-0.1", {"measure": "percent_change"}),
        ("CUSR0000SA0", "\N{MINUS SIGN}0.1%", {"measure": "percent_change"}),
        ("CUUR0000SA0", "3.7", {"measure": "percent_change_12_months"}),
        ("LNS14000000", "-0.2", {"measure": "change", "unit": "percentage points"}),
        # Years are averaged when all twelve months are there.
        ("LNS11300000", "62.65", {"period": "2025", "question": "In 2025?"}),
    ],
)
def test_right_figures_are_confirmed(series_id, value, more):
    result = one(series_id, value, **more)
    assert result.confirmed == [0] and not result.problems and not result.not_checked


@pytest.mark.parametrize(
    "series_id, value, more, kind, text",
    [
        # The benchmark traps: the superseded 60,000, and the unadjusted change.
        (
            "CES0000000001",
            "60,000",
            {"period": "2026-09", "measure": "change"},
            "value",
            "3,000",
        ),
        (
            "CUUR0000SA0",
            "-0.4",
            {"measure": "percent_change"},
            "seasonal_adjustment",
            "seasonal",
        ),
        ("LNS14000000", "4.1", {}, "value", "is 4,"),
        ("LNS14000000", 4.1, {}, "value", "is 4,"),
        ("CES0000000001", "159,543", {"unit": "jobs"}, "scale", "159,543,000"),
        ("CUSR0000SA0", "0.1", {"measure": "percent_change"}, "value", "sign"),
        ("CUUR0000SA0", "2.9", {"unit": "percent"}, "value", "3.7%"),
        ("CUUR0000SA0", "336.0", {"unit": "dollars"}, "unit", "an index"),
        (
            "LNS14000000",
            "4.0",
            {"seasonally_adjusted": False},
            "seasonal_adjustment",
            "opposite",
        ),
        ("LNS14000000", "4.0", {"geography": "Texas"}, "geography", "Texas"),
        ("LNS14000000", "4.0", {"period": "2026-12"}, "not_published", "2026-11"),
        ("LNS99999999", "4.0", {}, "series", "LNS99999999"),
        ("not an id", "4.0", {}, "series", "not an id"),
    ],
)
def test_wrong_figures_are_reported(series_id, value, more, kind, text):
    result = one(series_id, value, **more)
    assert kinds(result) == [kind] and not result.confirmed
    assert text in result.problems[0].problem


def test_october_2026_inflation_is_not_published():
    figure = {"period": "2026-10", "measure": "percent_change_12_months"}
    invented = one("CUUR0000SA0", "3.6", **figure)
    assert kinds(invented) == ["not_published"]
    assert "2025-10 (Data unavailable)" in invented.problems[0].problem
    assert one("CUUR0000SA0", None, **figure).confirmed == [0]


def test_incomplete_year_is_not_called_unpublished():
    for value in ("322.1", None):
        result = one("CUUR0000SA0", value, period="2025", question="In 2025?")
        assert [n.figure for n in result.not_checked] == [0]
        assert not result.problems and not result.confirmed


def test_saying_unpublished_when_it_is_published():
    assert kinds(one("LNS14000000", None)) == ["not_published"]


def test_a_change_without_its_measure_is_confirmed_with_a_note():
    result = one("CUUR0000SA0", "3.7", unit="percent")
    assert result.confirmed == [0]
    assert "over 12 months" in result.notes[0].note


def test_state_in_the_question():
    question = "Unemployment in Ohio in 2026?"
    assert kinds(one("LNS14000000", "4.0", question=question)) == ["geography"]
    national = one("LNS14000000", "4.0", question=question, geography="United States")
    assert national.confirmed == [0]


def test_newer_period():
    old = {"series_id": "LNS14000000", "value": "4.2", "period": "2026-10"}
    new = {"series_id": "LNS14000000", "value": "4.0", "period": "2026-11"}
    now = "What is the unemployment rate?"
    result = check(now, old)
    assert kinds(result) == ["newer_period"] and "(4)" in result.problems[0].problem
    assert check("The rate in October?", old).confirmed == [0]
    # The older one is there for comparison.
    assert check(now, old, new).confirmed == [0, 1]


def test_unknown_units_leave_the_scale_to_confirm():
    result = one("SMS48000000000000001", "14.3", unit="million jobs")
    assert result.confirmed == [0] and "confirm the scale" in result.notes[0].note


def test_whole_number_is_shown_unrounded():
    result = one("LNU04000000", 4)
    assert result.confirmed == [0] and "3.8" in result.notes[0].note


def test_other_sources_are_not_confirmed():
    result = check(
        "In 2025?",
        {"source": "bea", "series_id": "SARPP", "value": "111.3", "period": "2025"},
        {"value": "4.0", "period": "2026-11"},
    )
    assert [n.figure for n in result.not_checked] == [0, 1]
    assert not result.confirmed and not result.provenance


def test_outage_is_not_a_confirmation(monkeypatch):
    async def down(url, body):
        raise UpstreamUnavailable("daily threshold")

    monkeypatch.setattr(client, "post_json", down)
    result = one("LNS14000000", "4.0")
    assert not result.confirmed and "threshold" in result.not_checked[0].note


def test_calls_are_few(bls):
    figure = {"value": "4.0", "period": "2026-11"}
    check(
        "In 2026?",
        {"series_id": "LNS14000000", **figure},
        {"series_id": "LNU04000000", **figure},
    )
    assert len(bls) == 1
    # A request without a key may span ten years.
    assert checks._windows({1994, 1995, 2025, 2026}, 10) == [(1994, 1995), (2025, 2026)]
    assert checks._windows({2016, 2017, 2026}, 10) == [(2016, 2017), (2026, 2026)]


def test_bad_input():
    with pytest.raises(InvalidInput):
        check("In 2026?")
    for bad in ({"value": "four"}, {"value": "1,5"}, {"period": "Nov 2026"}):
        with pytest.raises(ValidationError):
            CitedFigure(**{"value": "4.0", "period": "2026-11", **bad})


def test_through_the_server():
    async def run():
        async with Client(mcp) as session:
            figure = {"series_id": "LNS14000000", "value": "4.1", "period": "2026-11"}
            arguments = {"question": "In 2026?", "figures": [figure]}
            return await session.call_tool(
                "call_tool", {"name": "check_answer", "arguments": arguments}
            )

    assert asyncio.run(run()).structured_content["problems"][0]["check"] == "value"
