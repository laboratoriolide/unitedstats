"""Offline tests. The replies follow the BEA API guide and carry figures BEA published
on December 10 and 23, 2026, cut to a few rows. scripts/live_check_bea.py checks the
real API."""

import asyncio
import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from test_reproduce import run_script

from unitedstats.bea import api, constants, request, tools
from unitedstats.core import cache, http
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamUnavailable
from unitedstats.reproduce.tools import reproduce_code

KEY = "MADE-UP-KEY"


def nipa(line, code, label, metric, unit, scale, values):
    return [
        {
            "TableName": "T",
            "SeriesCode": code,
            "LineNumber": str(line),
            "LineDescription": label,
            "TimePeriod": period,
            "METRIC_NAME": metric,
            "CL_UNIT": unit,
            "UNIT_MULT": scale,
            "DataValue": value,
            "NoteRef": "T",
        }
        for period, value in values.items()
    ]


def growth(line, code, label, values):
    rate = "Percent change, annual rate"
    return nipa(line, code, label, "Fisher Quantity Index", rate, "0", values)


def note(title):
    return [
        {
            "NoteRef": "T",
            "NoteText": f"{title} - LastRevised: December 23, 2026",
        }
    ]


GDP = "Gross domestic product"
NATIONAL = {
    ("T10101", "Q"): {
        "Data": growth(
            1,
            "A191RL",
            GDP,
            {"2025Q4": "0.2", "2026Q1": "2.5", "2026Q2": "2.2", "2026Q3": "4.3"},
        )
        + growth(2, "DPCERL", "Personal consumption expenditures", {"2026Q2": "-1.0"})
        + growth(20, "A255RL", "Goods", {"2026Q3": "1.0"}),
        "Notes": note("Table 1.1.1. Percent Change [Percent]"),
    },
    ("T10101", "A"): {
        "Data": growth(1, "A191RL", GDP, {"2025": "2.1"}),
        "Notes": note("Table 1.1.1. Percent Change [Percent]"),
    },
    ("T10105", "Q"): {
        "Data": nipa(
            1,
            "A191RC",
            GDP,
            "Current Dollars",
            "Level",
            "6",
            {"2026Q2": "32,563,030", "2026Q3": "33,067,806"},
        ),
        "Notes": note("Table 1.1.5. Gross Domestic Product [Billions of dollars]"),
    },
    ("T20804", "M"): {
        "Data": nipa(
            1,
            "DPCERG",
            "PCE",
            "Fisher Price Index",
            "Level",
            "0",
            {"2026M10": "132.0"},
        ),
        "Notes": note("Table 2.8.4. Price Indexes"),
    },
}


def places(values):
    return [
        {
            "Code": "X",
            "GeoFips": "00000",
            "GeoName": name,
            "TimePeriod": year,
            "CL_UNIT": "Index",
            "UNIT_MULT": "0",
            "DataValue": value,
        }
        for name, pair in values.items()
        for year, value in zip(("2024", "2025"), pair, strict=True)
    ]


UPDATED = {"NoteRef": "", "NoteText": "Last updated: December 10, 2026-- new for 2025."}
REAL = "Real personal income (millions of constant (2017) dollars)"
STATES = {
    ("SARPP", "1"): {
        "Statistic": "RPPs: All items",
        "UnitOfMeasure": "Index",
        "Data": places(
            {
                "United States": ("100.000", "100.000"),
                "Arkansas": ("86.750", "86.075"),
                "California": ("110.912", "111.341"),
                "Hawaii *": ("109.657", "109.812"),
                "Iowa": ("87.919", "(NA)"),
                "Far West": ("105.0", "106.0"),
            }
        ),
        "Notes": [UPDATED, {"NoteRef": "(NA)", "NoteText": "(NA) Not available."}],
    },
    ("SARPI", "1"): {
        "Statistic": f"{REAL} 1/",
        "UnitOfMeasure": "Millions of constant 2017 dollars",
        "Data": places(
            {
                "United States": ("20,245,301.9", "20,751,871.1"),
                "Iowa": ("193,120.8", "192,027.3"),
            }
        ),
        "Notes": UPDATED,
    },
}
LINES = {
    "ParamValue": [
        {"Key": "2", "Desc": "[SARPP] RPPs: Goods"},
        {"Key": "1", "Desc": "[SARPP] RPPs: All items"},
    ]
}


def answer(params):
    """What the API would send. Like the real one, it repeats the key."""
    if params["UserID"] != KEY:
        error = {"APIErrorCode": "1", "APIErrorDescription": "Invalid API UserId."}
        found = {"Error": error}
    elif params["method"] == "GetParameterValuesFiltered":
        found = LINES
    elif params["datasetname"] == "NIPA":
        found = NATIONAL.get((params["TableName"], params["Frequency"]))
    else:
        assert params["GeoFips"] == "STATE"
        found = STATES.get((params["TableName"], params["LineCode"]))
    text = f"Invalid value for {params['UserID']}"
    none = {"Error": {"APIErrorCode": "101", "APIErrorDescription": text}}
    echo = [{"ParameterName": "USERID", "ParameterValue": params["UserID"]}]
    return {
        "BEAAPI": {"Request": {"RequestParam": echo}, "Results": found or none},
    }


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    cache.clear()
    monkeypatch.setenv("BEA_API_KEY", KEY)
    made = []

    async def get_json(url, params):
        made.append(params)
        return answer(params)

    monkeypatch.setattr(api, "get_json", get_json)
    yield made
    cache.clear()


def table(*args, **kwargs):
    return asyncio.run(tools.bea_get_table(*args, **kwargs))


def state(*args, **kwargs):
    return asyncio.run(tools.bea_get_state_data(*args, **kwargs))


def test_gdp_growth(calls):
    result = table("1.1.1", lines=[1])
    [gdp] = result.series
    assert (gdp.label, gdp.units) == (
        "Gross domestic product",
        "Percent change, annual rate",
    )
    assert [(o.period, o.value) for o in gdp.observations] == [
        ("2026-Q3", 4.3),
        ("2026-Q2", 2.2),
        ("2026-Q1", 2.5),
        ("2025-Q4", 0.2),
    ]
    assert "quarterly, last revised December 23, 2026" in result.citation
    assert table("T10101", lines=[1]).provenance.cached
    assert len(calls) == 1
    assert result.last_revised == "December 23, 2026"
    assert "not endorsed or certified" in result.provenance.notice


def test_annual_change_is_not_called_an_annual_rate():
    [gdp] = table("T10101", lines=[1], frequency="A").series
    assert gdp.units == "Percent change"
    assert [(o.period, o.value) for o in gdp.observations] == [("2025", 2.1)]


def test_dollars_warn_about_annual_rates():
    result = table("T10105", last_n=1)
    assert result.series[0].observations[0].value == 33_067_806
    assert result.series[0].units == "Millions of dollars"
    assert "do not add periods up" in result.warnings[0]


def test_a_series_that_ends_early_is_not_passed_off_as_current():
    result = table("T10101", lines=[1, 2], last_n=1)
    assert [s.line for s in result.series] == [1]
    assert "line 2" in result.warnings[0]


def test_years():
    result = table("T10101", lines=[1], start_year=2025, end_year=2025)
    assert [o.period for o in result.series[0].observations] == ["2025-Q4"]


def test_ranking_of_states():
    result = state("SARPP", 1)
    assert [(a.area, a.observations[0].value) for a in result.areas] == [
        ("United States", 100.0),
        ("California", 111.341),
        ("Hawaii", 109.812),
        ("Arkansas", 86.075),
        ("Iowa", None),
    ]
    assert result.areas[-1].observations[0].note == "(NA)"
    assert result.notes == ["(NA) Not available."]
    assert result.last_updated == "December 10, 2026-- new for 2025."
    assert result.title == "Regional price parities by state"
    assert not result.warnings


def test_price_parities_warn_across_years():
    assert "not inflation" in state("SARPP", 1, ["CA"], last_n=2).warnings[0]


def test_change_in_real_income():
    result = state("sarpi", 1, ["ia"], percent_change=True)
    [iowa] = result.areas
    assert (iowa.area, iowa.observations[0].percent_change) == ("Iowa", -0.6)
    assert result.label == REAL
    assert "last updated December 10, 2026, BEA Data API" in result.citation


def test_lines_and_search():
    assert [x.line for x in asyncio.run(tools.bea_list_lines("SARPP")).lines] == [1, 2]
    assert [x.line for x in asyncio.run(tools.bea_list_lines("1.1.1")).lines] == [1]

    monthly = asyncio.run(tools.bea_list_lines("2.8.4"))
    assert [(x.line, x.units) for x in monthly.lines] == [(1, "Index")]

    def first(query):
        return tools.bea_search_tables(query).matches[0].table

    assert first("real GDP growth") == "T10101"
    assert first("cost of living by state") == "SARPP"
    assert first("personal saving rate") == "T20100"


@pytest.mark.parametrize(
    "number, table_id",
    [
        ("1.1.1", "T10101"),
        ("Table 2.1", "T20100"),
        ("1.10", "T11000"),
        ("2.2B", "T20200B"),
        ("7.2.1A", "T70201A"),
        ("u002au", "U002AU"),
    ],
)
def test_table_numbers(number, table_id):
    assert request.national_table(number) == table_id


def test_bad_requests():
    for call in [
        lambda: table("GDP"),
        lambda: table("T10101", lines=[99]),
        lambda: table("T10101", last_n=0),
        lambda: state("SARPP", 1, ["Ontario"]),
        lambda: state("../SARPP", 1),
        lambda: reproduce_code("bea_get_table", {"table": 'T1"); import os #'}),
        lambda: reproduce_code("bea_get_state_data", {"table": "SARPP"}),
    ]:
        with pytest.raises(InvalidInput):
            call()
    with pytest.raises(NotFound):
        state("SARPP", 9)
    with pytest.raises(NotFound):
        table("T99999")
    with pytest.raises(NotFound):
        table("T10101", start_year=1900, end_year=1901)


def test_results_are_kept_until_the_next_release():
    before = datetime(2026, 12, 23, 13, 0, tzinfo=UTC)
    after = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)
    assert api.seconds_to_refresh(before) == 3600
    assert api.seconds_to_refresh(after) == 24 * 3600


def test_without_a_key(monkeypatch):
    monkeypatch.delenv("BEA_API_KEY")
    with pytest.raises(UpstreamUnavailable, match="needs a free key"):
        table("T10101")
    assert tools.bea_search_tables("gdp").matches


def test_a_wrong_key_is_not_reported_as_missing_data(monkeypatch):
    monkeypatch.setenv("BEA_API_KEY", "wrong")
    with pytest.raises(UpstreamUnavailable, match="Invalid API UserId"):
        table("T10101")


def test_the_key_never_leaves_the_server(monkeypatch, caplog):
    texts = [table("T10101").model_dump_json(), state("SARPP", 1).model_dump_json()]
    with pytest.raises(NotFound) as refused:
        table("T99999")
    texts.append(str(refused.value))
    texts += [
        s.code
        for tool, arguments in [
            ("bea_get_table", {"table": "T10101"}),
            ("bea_get_state_data", {"table": "SARPP", "line": 1}),
        ]
        for s in reproduce_code(tool, arguments).scripts
    ]

    # A failure of the site itself, through the real HTTP code.
    monkeypatch.undo()
    monkeypatch.setenv("BEA_API_KEY", KEY)
    cache.clear()
    client = httpx.AsyncClient

    def fake_client(**kwargs):
        transport = httpx.MockTransport(lambda request: httpx.Response(403))
        return client(transport=transport, **kwargs)

    monkeypatch.setattr(http.httpx, "AsyncClient", fake_client)
    with caplog.at_level("INFO"), pytest.raises(ValueError) as failed:
        table("T10101")
    texts += [str(failed.value), caplog.text]
    assert "403" in texts[-2]
    assert not [t for t in texts if KEY in t]


@pytest.fixture
def fake_bea():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            reply = answer(dict(parse_qsl(urlsplit(self.path).query)))
            self.wfile.write(json.dumps(reply).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/data"
    server.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("years", [{"last_n": 3}, {"start_year": 2026}])
def test_table_script_matches_the_tool(language, years, fake_bea, tmp_path):
    arguments = {"table": "1.1.1", "lines": [1, 2], **years}
    code = reproduce_code("bea_get_table", arguments, language)
    rows = run_script(code, language, fake_bea, tmp_path, constants.API_URL)
    raw = tmp_path / "data/raw/bea_T10101.json"
    assert KEY not in raw.read_text()
    got = [(int(r["line"]), r["period"], float(r["value"])) for r in rows]
    assert got == [
        (s.line, o.period, o.value)
        for s in table(**arguments).series
        for o in s.observations
    ]


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {"table": "SARPP", "line": 1},
        {"table": "SARPI", "line": 1, "states": ["IA", "US"], "percent_change": True},
        {"table": "SARPP", "line": 1, "states": ["Hawaii"], "start_year": 2024},
    ],
)
def test_state_script_matches_the_tool(language, arguments, fake_bea, tmp_path):
    code = reproduce_code("bea_get_state_data", arguments, language)
    rows = run_script(code, language, fake_bea, tmp_path, constants.API_URL)

    def number(text):
        return None if text in ("NA", None) else float(text)

    got = {
        (r["area"], r["period"], number(r["value"]), number(r.get("percent_change")))
        for r in rows
    }
    assert got == {
        (a.area, o.period, o.value, o.percent_change)
        for a in state(**arguments).areas
        for o in a.observations
    }
