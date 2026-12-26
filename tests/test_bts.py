import asyncio
import copy
import json
import runpy
from collections import Counter
from datetime import UTC, datetime
from urllib.error import HTTPError

import bts_api
import pytest

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bts import client, transport
from unitedstats.bts.constants import PAGE_SIZE
from unitedstats.bts.scripts import transport_scripts
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download


@pytest.fixture(autouse=True)
def api(monkeypatch):
    """The saved replies. Returns them, so that a test can change one."""
    cache.clear()
    tables = copy.deepcopy(bts_api.TABLES)

    async def get_file(url):
        return bts_api.reply(url, tables)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 25, tzinfo=UTC)

    monkeypatch.setattr(client, "get_file", get_file)
    monkeypatch.setattr(transport, "datetime", Clock)
    yield tables
    cache.clear()


def get(*series, **more):
    return asyncio.run(transport.get_transport(series, **more))


def values(*series, **more):
    result = get(*series, **more)
    return {o.period: o.value for o in result.series[0].observations}


def test_figures_match_what_the_agencies_publish():
    # FHWA, Traffic Volume Trends of September 2026: 280,960 million, 278.1 adjusted.
    assert values("vehicle_miles", start="2026-09") == {"2026-09": 280_960_000_000}
    adjusted = values("vehicle_miles", start="2026-09", seasonally_adjusted=True)
    assert adjusted == {"2026-09": 278_148_000_000}
    # BTS's release for September 2026: 76.4 million passengers, 80.4 adjusted.
    assert values("air_passengers", start="2026-09") == {"2026-09": 76_403_000}
    # EIA's own series.
    assert values("gasoline_price", start="2026-11") == {"2026-11": 3.820}
    assert values("diesel_price", start="2026-11") == {"2026-11": 5.905}
    # NHTSA, DOT HS 813 875, table 1.
    assert values("traffic_deaths", start="2024", end="2024") == {
        "2024-Q1": 8574,
        "2024-Q2": 10107,
        "2024-Q3": 10505,
        "2024-Q4": 10068,
    }
    assert values("traffic_deaths", yearly=True, start="2024", end="2024") == {
        "2024": 39254
    }


def test_units_and_who_makes_the_figures():
    result = get("flights_on_time", "transit_trips", "traffic_death_rate")
    on_time, transit, rate = result.series
    assert on_time.observations[-1].value == 76.6
    assert on_time.units == "Percent of flights"
    assert transit.observations[-1].value == 322_306_175 + 320_201_223 + 18_516_408
    assert "Federal Transit Administration" in transit.agency
    assert rate.observations[-1].model_dump() == {"period": "2026-Q2", "value": 1.05}
    assert len(result.provenance) == 1
    assert "National Highway Traffic Safety" in result.citations[0]
    assert "updated 2026-12-11" in result.citations[0]


def test_two_datasets_give_two_citations():
    result = get("air_passengers", "gasoline_price")
    assert len(result.citations) == len(result.provenance) == 2
    assert "Energy Information" not in result.citations[0]
    assert "Energy Information" in result.citations[1]


def test_default_periods():
    result = get("air_passengers", "traffic_deaths")
    months, quarters = (s.observations for s in result.series)
    assert (months[0].period, months[-1].period) == ("2025-09", "2026-09")
    assert (quarters[0].period, quarters[-1].period) == ("2024-Q1", "2026-Q1")


def test_the_month_that_bts_lists_twice():
    # NHTSA has 10,386 for that quarter. BTS's other value belongs to 2025-Q2.
    assert values("traffic_deaths", start="2023-Q2", end="2023-Q2") == {
        "2023-Q2": 10386
    }
    result = get("traffic_deaths", start="2025", end="2025")
    assert [o.value for o in result.series[0].observations] == [8120, None, 10055, 9410]
    assert "9,055" in result.warnings[0]
    result = get("traffic_deaths", yearly=True)
    years = {o.period: o.value for o in result.series[0].observations}
    assert years == {"2023": 41025, "2024": 39254, "2025": None}
    assert "36,640" in result.warnings[0]
    assert "April 2023" not in " ".join(get("traffic_deaths", start="2026").warnings)


def test_another_month_listed_twice_has_no_value(api):
    extra = next(r for r in api["crem-w557"] if r["date"].startswith("2026-10"))
    api["crem-w557"].append(extra | {"highway_fuel_prices_regular": "9.99"})
    result = get("gasoline_price", "diesel_price")
    assert result.series[0].observations[-2].model_dump() == {
        "period": "2026-10",
        "value": None,
    }
    assert "2026-10 twice for gasoline_price" in result.warnings[0]
    assert "4.31 and 9.99" in result.warnings[0]
    assert result.series[1].observations[-2].value == 6.252


def test_a_missing_part_leaves_no_total(api):
    row = next(r for r in api["crem-w557"] if r["date"].startswith("2026-05"))
    del row["system_use_transit_ridership_2"]
    found = values("transit_trips")
    assert found["2026-05"] is None
    assert found["2026-06"]


def test_a_year_that_is_not_over_has_no_total():
    result = get("air_passengers", yearly=True)
    assert [o.period for o in result.series[0].observations] == ["2023", "2024", "2025"]
    assert any("made by this server" in w for w in result.warnings)
    with pytest.raises(NotFound, match="only when it is complete"):
        get("air_passengers", yearly=True, start="2026")


def test_a_series_that_stopped_is_not_given_as_current(api):
    for row in api["crem-w557"]:
        if row["date"] > "2026-07":
            row.pop("highway_fuel_prices_regular", None)
    result = get("gasoline_price", "diesel_price")
    assert "stopped updating gasoline_price" in result.warnings[0]
    assert "2026-06" in result.warnings[0]
    assert not any("updating diesel_price" in w for w in result.warnings)
    assert result.series[0].newest_period == "2026-06"


def test_no_series_looks_stopped_today():
    names = list(transport.SERIES)
    assert not any("stopped updating" in w for w in get(*names).warnings)


def test_periods_without_figures():
    with pytest.raises(NotFound, match="2023-01 to 2026-08"):
        get("transit_trips", start="2026-10")
    result = get("transit_trips", start="2026-07", end="2026-12")
    assert "The newest figure of transit_trips is for 2026-08." in result.warnings


@pytest.mark.parametrize(
    "series, more, message",
    [
        ([], {}, "at least one"),
        (["gasoline_price"], {"yearly": True}, "cannot be added"),
        (["freight_index"], {"yearly": True}, "cannot be added"),
        (["traffic_deaths"], {"seasonally_adjusted": True}, "no seasonally adjusted"),
        (
            ["air_passengers"],
            {"seasonally_adjusted": True, "yearly": True},
            "unadjusted months",
        ),
        (["air_passengers"], {"yearly": True, "start": "2024-05"}, "like '2025'"),
        (["air_passengers"], {"start": "2025-13"}, "not a period"),
        (["air_passengers"], {"start": "2026", "end": "2025"}, "after the end"),
    ],
)
def test_wrong_arguments(series, more, message):
    with pytest.raises(InvalidInput, match=message):
        get(*series, **more)


def test_replies_that_cannot_be_used(api, monkeypatch):
    for row in api["crem-w557"]:
        row.pop("safety_highway_fatalities", None)
    with pytest.raises(UpstreamError, match="nothing for safety_highway_fatalities"):
        get("gasoline_price")

    for content, message in (
        (b"not json", "JSON"),
        (b'{"error": true}', "shape"),
        (json.dumps([{"date": "2026-01-01"}] * PAGE_SIZE).encode(), "cut its reply"),
    ):

        async def answer(url, content=content):
            return Download(content, bts_api.NOW)

        monkeypatch.setattr(client, "get_file", answer)
        with pytest.raises(UpstreamError, match=message):
            get("gasoline_price")


def cited(series_id, value, period, **more):
    figure = CitedFigure(
        source="bts", series_id=series_id, value=value, period=period, **more
    )
    question = f"What was it in {period[:4]}?"
    return asyncio.run(check_answer(question, [figure]))


@pytest.mark.parametrize(
    "series_id, value, period, more",
    [
        ("traffic_deaths", "10,107", "2024-Q2", {}),
        ("traffic_deaths", "39,254", "2024", {}),
        ("Air_Passengers", "76.4", "2026-09", {"unit": "million passengers"}),
        ("air_passengers-adjusted", "80.4", "2026-09", {"unit": "million passengers"}),
        ("vehicle_miles", "281.0", "2026-09", {"unit": "billion miles"}),
        ("gasoline_price", "3.82", "2026-11", {"unit": "dollars per gallon"}),
        ("flights_on_time", "76.6", "2026-09", {"unit": "percent"}),
        ("freight_index", "135.0", "2025-03", {}),
    ],
)
def test_right_figures_are_confirmed(series_id, value, period, more):
    result = cited(series_id, value, period, **more)
    assert result.confirmed == [0], result


def test_wrong_figures_are_caught():
    assert cited("traffic_deaths", "9,055", "2023-Q2").problems[0].check == "value"
    # A year with a missing quarter has no total to compare with.
    assert cited("traffic_deaths", "27,585", "2025").confirmed == []
    assert cited("gasoline_price", "3.2", "2024").confirmed == []
    assert cited("traffic_deaths-adjusted", "1", "2024-Q1").confirmed == []
    assert cited("car_crashes", "1", "2024-Q1").confirmed == []


@pytest.mark.parametrize("status", [500, 503])
@pytest.mark.parametrize(
    "arguments",
    [
        {"series": ["traffic_deaths"], "yearly": True},
        {"series": ["air_passengers", "freight_index"], "seasonally_adjusted": True},
        {"series": ["transit_trips", "gasoline_price"], "start": "2025", "end": "2025"},
    ],
)
def test_python_script_gives_the_same_rows(arguments, tmp_path, monkeypatch, status):
    """Runs the script on the saved replies, without the network.

    Each address is unavailable twice first, as the site is at times.
    """
    script = transport_scripts(**arguments).scripts[0].code
    asked = Counter()

    class Reply:
        def __init__(self, request, timeout):
            asked[request.full_url] += 1
            if asked[request.full_url] < 3:
                raise HTTPError(request.full_url, status, "Temporary error", {}, None)
            self.content = bts_api.reply(request.full_url).content

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            return self.content

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("urllib.request.urlopen", Reply)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    path = tmp_path / "script.py"
    path.write_text(script, encoding="utf-8")
    data = runpy.run_path(str(path))["data"]
    rows = [(r["series"], r["period"], r["value"]) for r in data.to_dicts()]
    result = asyncio.run(transport.get_transport(**arguments))
    assert rows == [
        (s.series, o.period, o.value) for s in result.series for o in s.observations
    ]


def test_scripts_refuse_what_the_tool_refuses():
    with pytest.raises(InvalidInput):
        transport_scripts(series=["gasoline_price"], yearly=True)
