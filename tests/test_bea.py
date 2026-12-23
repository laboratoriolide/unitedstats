"""Offline tests. The files below copy the layout and the figures BEA published on
December 10 and 23, 2026, cut to a few rows."""

import asyncio
import io
import threading
import zipfile
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from test_reproduce import run_script

from unitedstats.bea import constants, files, national, request, tools
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.http import Download
from unitedstats.reproduce.tools import reproduce_code

TABLES = """TableId,TableTitle\r
T10101,"Table 1.1.1. Percent Change From Preceding Period in Real Gross Domestic Product"\r
T10105,"Table 1.1.5. Gross Domestic Product"\r
T20100,"Table 2.1. Personal Income and Its Disposition"\r
"""
REGISTER = """%SeriesCode,SeriesLabel,MetricName,CalculationType,DefaultScale,TableId:LineNo,SeriesCodeParents
A072RC,"Personal saving as a percentage of disposable personal income","Ratio","Level",0,T20100:35,NONE
A191RC,"Gross domestic product","Current Dollars","Level",-6,T10105:1|T11705:1,A001RC|A712RC
A191RL,"Gross domestic product","Fisher Quantity Index","Percent change, annual rate",0,T10101:1|T10102:1,NONE
A255RL,"Goods","Fisher Quantity Index","Percent change, annual rate",0,T10101:20|T10501:50,NONE
DPCERL,"Personal consumption expenditures","Fisher Quantity Index","Percent change, annual rate",0,T10101:2,NONE
"""
QUARTERLY = """%SeriesCode,Period,Value
A191RC,2026Q2,"32,563,030"
A191RC,2026Q3,"33,067,806"
A191RL,2025Q4,"0.2"
A191RL,2026Q1,"2.5"
A191RL,2026Q2,"2.2"
A191RL,2026Q3,"4.3"
DPCERL,2026Q2,"-1.0"
"""
HEADER = (
    "GeoFIPS,GeoName,Region,TableName,LineCode,IndustryClassification,Description,Unit"
)
SARPP = f"""{HEADER},2024,2025
 "00000","United States", ,SARPP,1,"...","RPPs: All items ","Index",100.000,100.000
 "05000","Arkansas",5,SARPP,1,"...","RPPs: All items ","Index",86.750,86.075
 "06000","California",8,SARPP,1,"...","RPPs: All items ","Index",110.912,111.341
 "15000","Hawaii *",8,SARPP,1,"...","RPPs: All items ","Index",109.657,109.812
 "19000","Iowa",4,SARPP,1,"...","RPPs: All items ","Index",87.919,(NA)
 "05000","Arkansas",5,SARPP,2,"..."," RPPs: Goods ","Index",93.621,91.770
"Note: See the included footnote file."
"SARPP: Regional price parities by state "
"Last updated: December 10, 2026-- new statistics for 2025."
"U.S. Bureau of Economic Analysis"
"""
REAL = "Real personal income (millions of constant (2017) dollars) 1/"
SARPI = f"""{HEADER},2024,2025
 "00000","United States", ,SARPI,1,"..."," {REAL}","Millions",20245301.9,20751871.1
 "19000","Iowa",4,SARPI,1,"..."," {REAL}","Millions",193120.8,192027.3
"Note: See the included footnote file."
"SARPI: Real personal income by state 1."
"Last updated: December 10, 2026."
"U.S. Bureau of Economic Analysis"
"""
FOOTNOTES = """<HTML><BODY><UL>
<LI>1.&nbsp;Real personal income is personal income divided by the RPPs.</LI>
<LI>(NA)&nbsp;Not available.</LI>
<LI> &nbsp;Last updated: December 10, 2026.</LI>
</UL></BODY></HTML>"""


def make_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("SARPP_STATE_2008_2025.csv", SARPP)
        archive.writestr("SARPP__Footnotes.html", FOOTNOTES)
        archive.writestr("SARPI_STATE_2008_2025.csv", SARPI)
        archive.writestr("SARPI__Footnotes.html", FOOTNOTES)
    return buffer.getvalue()


PUBLISHED = {
    "TablesRegister.txt": TABLES.encode(),
    "SeriesRegister.txt": REGISTER.encode(),
    "NipaDataQ.txt": QUARTERLY.encode(),
    "NipaDataA.txt": b"%SeriesCode,Period,Value\nA191RL,2025,2.1\n",
    "SARPP.zip": make_zip(),
}


@pytest.fixture(autouse=True)
def downloads(monkeypatch):
    cache.clear()
    calls = []

    async def get_file(url):
        calls.append(url)
        changed = datetime(2026, 12, 23, 13, 30, tzinfo=UTC)
        return Download(PUBLISHED[url.split("/")[-1]], datetime.now(UTC), changed)

    monkeypatch.setattr(files, "get_file", get_file)
    yield calls
    cache.clear()


def table(*args, **kwargs):
    return asyncio.run(tools.bea_get_table(*args, **kwargs))


def state(*args, **kwargs):
    return asyncio.run(tools.bea_get_state_data(*args, **kwargs))


def test_gdp_growth(downloads):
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
    assert "quarterly, file of 2026-12-23" in result.citation
    assert table("T10101", lines=[1]).provenance.cached
    assert len(downloads) == len(set(downloads)) == 3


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
    assert result.footnotes == ["(NA) Not available."]
    assert result.title == "Regional price parities by state"
    assert not result.warnings


def test_price_parities_warn_across_years():
    assert "not inflation" in state("SARPP", 1, ["CA"], last_n=2).warnings[0]


def test_change_in_real_income():
    result = state("sarpi", 1, ["ia"], percent_change=True)
    [iowa] = result.areas
    assert (iowa.area, iowa.observations[0].percent_change) == ("Iowa", -0.6)
    assert result.label == REAL.removesuffix(" 1/")
    assert result.title == "Real personal income by state"
    assert "divided by the RPPs" in result.footnotes[0]
    assert "last updated December 10, 2026, https" in result.citation


def test_lines_and_search():
    assert [x.line for x in asyncio.run(tools.bea_list_lines("SARPP")).lines] == [1, 2]
    assert [x.line for x in asyncio.run(tools.bea_list_lines("1.1.1")).lines] == [
        1,
        2,
        20,
    ]

    def first(query):
        return asyncio.run(tools.bea_search_tables(query)).matches[0]

    assert first("real GDP growth").table == "T10101"
    assert first("cost of living by state").table == "SARPP"
    saving = first("personal saving rate")
    assert (saving.table, saving.matching_lines[0].line) == ("T20100", 35)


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
        lambda: state("SARPP", 9),
        lambda: state("SARPP", 1, ["Ontario"]),
        lambda: state("../SARPP", 1),
        lambda: reproduce_code("bea_get_table", {"table": 'T1"); import os #'}),
        lambda: reproduce_code("bea_get_state_data", {"table": "SARPP"}),
    ]:
        with pytest.raises(InvalidInput):
            call()
    with pytest.raises(NotFound):
        table("T99999")
    with pytest.raises(NotFound):
        table("T10101", start_year=1900, end_year=1901)


def test_files_are_kept_until_the_next_release():
    before = datetime(2026, 12, 23, 13, 0, tzinfo=UTC)
    after = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)
    assert files.seconds_to_refresh(before) == 3600
    assert files.seconds_to_refresh(after) == 24 * 3600


def test_values_match_whole_codes_only():
    content = b"%SeriesCode,Period,Value\nXA1,2025,9\nA1,2025,1\nA10,2025,2\n"
    assert national.read_values(content, "A1") == {"2025": 1.0}


@pytest.fixture
def fake_bea():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(PUBLISHED[self.path.split("/")[-1]])

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("years", [{"last_n": 3}, {"start_year": 2026}])
def test_table_script_matches_the_tool(language, years, fake_bea, tmp_path):
    arguments = {"table": "1.1.1", "lines": [1, 2], **years}
    code = reproduce_code("bea_get_table", arguments, language)
    rows = run_script(code, language, fake_bea, tmp_path, constants.NATIONAL_URL)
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
    rows = run_script(code, language, fake_bea, tmp_path, constants.REGIONAL_URL)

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
