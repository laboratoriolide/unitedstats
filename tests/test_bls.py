"""Offline tests: the BLS call is replaced with a saved response shape."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bls import client, constants
from unitedstats.bls.series import BY_ID
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamUnavailable

ROW = {
    "year": "2026",
    "period": "M11",
    "value": "4.0",
    "footnotes": [{"code": "P", "text": "preliminary"}],
}


def reply(data, status="REQUEST_SUCCEEDED", message=()):
    return {
        "status": status,
        "message": list(message),
        "Results": {"series": [{"seriesID": "LNS14000000", "data": data}]},
    }


@pytest.fixture
def fake(monkeypatch):
    cache.clear()
    monkeypatch.delenv("BLS_API_KEY", raising=False)
    calls = []

    def install(payload):
        async def post(url, body):
            calls.append((url, body))
            return payload

        monkeypatch.setattr(client, "post_json", post)
        return calls

    return install


def test_parses_and_caches(fake):
    calls = fake(reply([ROW]))
    first = asyncio.run(client.get_series(["lns14000000"]))
    second = asyncio.run(client.get_series(["LNS14000000"]))
    obs = first.series[0].observations[0]
    assert (obs.period, obs.value, obs.preliminary) == ("2026-11", 4.0, True)
    assert second.provenance.cached and len(calls) == 1
    assert ", seasonally adjusted, series LNS14000000" in first.series[0].citation
    assert "/v1/" in calls[0][0]


def test_key_uses_v2(fake, monkeypatch):
    calls = fake(reply([ROW]))
    monkeypatch.setenv("BLS_API_KEY", "test-key")
    result = asyncio.run(client.get_series(["LNS14000000"]))
    assert "/v2/" in calls[0][0]
    assert "test-key" not in result.model_dump_json()


@pytest.mark.parametrize(
    "code, expected",
    [("M13", "2026"), ("Q03", "2026-Q3"), ("S01", "2026-H1"), ("A01", "2026")],
)
def test_periods(code, expected):
    assert client._period("2026", code) == expected


def test_errors(fake):
    fake(reply([], message=["Series does not exist"]))
    with pytest.raises(NotFound):
        asyncio.run(client.get_series(["LNS14000000"]))
    with pytest.raises(InvalidInput):
        asyncio.run(client.get_series(["no spaces"]))
    with pytest.raises(InvalidInput):
        asyncio.run(client.get_series(["LNS14000000"], 2000, 2026))
    fake(reply([], status="REQUEST_NOT_PROCESSED", message=["daily threshold"]))
    with pytest.raises(UpstreamUnavailable):
        asyncio.run(client.get_series(["CES0000000001"]))


def test_empty_years_are_summed_up(fake):
    messages = [
        "No Data Available for Series LNS14000000 Year: 2024",
        "No Data Available for Series LNS11300000 Year: 2024",
        "Something else",
    ]
    fake(reply([ROW], message=messages))
    result = asyncio.run(client.get_series(["LNS14000000", "LNS11300000"], 2024, 2026))
    assert result.warnings == [
        "Something else",
        "No data in 2024 for 1 of the 1 series returned.",
        "No data for LNS11300000 in 2024-2026.",
    ]


JOBS, RATE, CPI = "CES0000000001", "LNS14000000", "CUUR0000SA0"
STATE, OTHER_STATE = "LASST480000000000003", "LASST060000000000003"


@pytest.fixture
def bls(monkeypatch):
    """BLS with a clock. Each series has one value a month, up to `newest`."""
    cache.clear()
    monkeypatch.delenv("BLS_API_KEY", raising=False)

    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return bls.now.astimezone(tz)

    class Bls:
        now = datetime(2026, 12, 23, 13, 0, tzinfo=UTC)  # 8:00 in Washington
        newest = "2026-10"
        spent = False
        unknown = ()

    async def post(url, body):
        bls.queries.append(body)
        await asyncio.sleep(0)
        if bls.spent:
            text = (
                "Request could not be serviced, as the daily threshold for total number "
                "of requests allocated to the user has been reached."
            )
            return {"status": "REQUEST_NOT_PROCESSED", "message": [text], "Results": {}}
        years = range(int(body["endyear"]), int(body["startyear"]) - 1, -1)
        rows = [
            {"year": str(y), "period": f"M{m:02}", "value": "4", "footnotes": [{}]}
            for y in years
            for m in range(12, 0, -1)
            if f"{y}-{m:02}" <= bls.newest
        ]
        return {
            "status": "REQUEST_SUCCEEDED",
            "message": [f"Invalid Series for Series {s}" for s in bls.unknown],
            "Results": {
                "series": [
                    {"seriesID": s, "data": [] if s in bls.unknown else rows}
                    for s in body["seriesid"]
                ]
            },
        }

    bls = Bls()
    bls.queries = []
    monkeypatch.setattr(client, "post_json", post)
    monkeypatch.setattr(client, "datetime", Now)
    monkeypatch.setattr(cache, "datetime", Now)
    monkeypatch.setattr(cache.time, "monotonic", lambda: bls.now.timestamp())
    yield bls
    cache.clear()


def get(*ids, start=None, end=None):
    return asyncio.run(client.get_series(list(ids), start, end))


def latest(*ids):
    result = asyncio.run(client.get_latest(list(ids)))
    return result.series[0].observations[0].period


def test_one_query_serves_every_way_to_ask_for_a_series(bls):
    assert latest(STATE, OTHER_STATE) == "2026-10"
    get(OTHER_STATE, STATE)
    result = get(STATE, start=2020, end=2021)
    assert len(bls.queries) == 1 and result.provenance.cached
    periods = [o.period for o in result.series[0].observations]
    assert (periods[0], periods[-1], len(periods)) == ("2021-12", "2020-01", 24)
    # As many years as BLS sends without a key.
    assert (bls.queries[0]["startyear"], bls.queries[0]["endyear"]) == ("2017", "2026")
    # Only what is missing is asked for: a series, or the years before.
    get(STATE, "LASST120000000000003")
    assert bls.queries[1]["seriesid"] == ["LASST120000000000003"]
    across = get(STATE, start=2015, end=2018).series[0].observations
    assert len(across) == 48 and across[0].period == "2018-12"
    assert (bls.queries[2]["startyear"], bls.queries[2]["endyear"]) == ("2007", "2016")
    get(STATE, start=2008, end=2010)
    assert len(bls.queries) == 3


def test_a_headline_series_brings_the_others_along(bls):
    get(JOBS, STATE)
    assert len(bls.queries[0]["seriesid"]) == len(BY_ID) + 1 <= constants.V1.max_series
    get(RATE, CPI)
    assert len(bls.queries) == 1
    get(OTHER_STATE)
    assert bls.queries[1]["seriesid"] == [OTHER_STATE]
    # The limit of a query holds.
    cache.clear()
    get(JOBS, *(f"LASST{n:02}0000000000003" for n in range(20)))
    assert len(bls.queries[2]["seriesid"]) == constants.V1.max_series


def test_callers_at_once_share_queries(bls):
    async def run():
        calls = [client.get_series([s]) for s in (JOBS, RATE, CPI, STATE)]
        return await asyncio.gather(*calls)

    results = asyncio.run(run())
    assert [r.series[0].series_id for r in results] == [JOBS, RATE, CPI, STATE]
    assert [len(q["seriesid"]) for q in bls.queries] == [len(BY_ID), 1]


def test_no_such_series_is_remembered(bls):
    bls.unknown = ("LNS99999999",)
    for _ in range(2):
        with pytest.raises(NotFound, match="Invalid Series"):
            get("LNS99999999")
    assert len(bls.queries) == 1
    cache.clear()
    assert get(STATE, "LNS99999999").warnings == [
        "Invalid Series for Series LNS99999999",
        "No data for LNS99999999 in 2024-2026.",
    ]
    # Its message is not about the other.
    assert not get(STATE).warnings and len(bls.queries) == 2


def test_years_that_cannot_exist_are_refused_unasked(bls):
    for years in ({"start": 2026, "end": 2027}, {"start": 1850, "end": 1855}):
        with pytest.raises(InvalidInput, match="from 1900 to 2026"):
            get(STATE, **years)
    assert not bls.queries


def test_the_new_figure_is_given_after_the_release(bls):
    assert latest(JOBS) == "2026-10"
    bls.now += timedelta(minutes=34)
    assert latest(JOBS) == "2026-10" and len(bls.queries) == 1
    bls.newest = "2026-11"
    bls.now += timedelta(minutes=2)  # 8:36
    assert latest(JOBS) == "2026-11" and len(bls.queries) == 2


def test_nothing_is_asked_until_midnight_once_the_queries_are_spent(bls):
    get(JOBS)
    bls.spent = True
    bls.now += timedelta(hours=1)
    # JOBS was read at 8:00, before the release of 8:30.
    result = get(JOBS, STATE)
    assert [s.series_id for s in result.series] == [JOBS]
    old, unread = result.warnings
    assert f"{JOBS} is as BLS gave it on 2026-12-23 13:00 UTC" in old
    assert STATE in unread and "until midnight, Eastern time" in unread
    for _ in range(3):
        with pytest.raises(UpstreamUnavailable, match="until midnight"):
            get(STATE)
    assert len(bls.queries) == 2
    bls.spent = False
    bls.now = datetime(2026, 12, 24, 4, 59, tzinfo=UTC)
    with pytest.raises(UpstreamUnavailable):
        get(STATE)
    bls.now = datetime(2026, 12, 24, 5, 1, tzinfo=UTC)
    assert not get(STATE).warnings
    assert len(bls.queries) == 3


def test_a_check_with_old_figures_says_so(bls):
    def check(*ids):
        figures = [CitedFigure(series_id=s, value="4", period="2026-10") for s in ids]
        return asyncio.run(check_answer("In October 2026?", figures))

    get(RATE)
    assert "13:00 UTC" not in str(check(RATE).notes) and len(bls.queries) == 1
    bls.spent = True
    bls.now += timedelta(hours=1)
    result = check(RATE, STATE)
    assert result.confirmed == [0] and "13:00 UTC" in str(result.notes)
    # Not read is not the same as not existing.
    assert [n.figure for n in result.not_checked] == [1] and not result.problems
