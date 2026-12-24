"""Offline tests: the BLS call is replaced with a saved response shape."""

import asyncio

import pytest

from unitedstats.bls import client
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
