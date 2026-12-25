"""Offline tests of Census's economic indicators."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

import pytest
from indicator_files import FILES, HV, MARTS

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.census import archive, files, indicators
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

SALES = "MARTS/44X72/SM/US/SA"
STARTS = "RESCONST/ASTARTS/TOTAL/US/SA"


@pytest.fixture(autouse=True)
def downloads(monkeypatch):
    cache.clear()
    urls = []

    async def get_file(url):
        urls.append(url)
        return Download(FILES[url], datetime(2026, 12, 25, tzinfo=UTC))

    monkeypatch.setattr(files, "get_file", get_file)
    yield urls
    cache.clear()


def get(*args):
    return asyncio.run(indicators.get_indicators(*args))


def search(query):
    return [m.indicator for m in asyncio.run(indicators.search(query)).matches]


def test_adjusted_and_unadjusted_are_two_series():
    adjusted, raw = get([SALES, "marts/44x72/sm/us/nsa"], 2026, 2026).series
    assert (adjusted.seasonally_adjusted, raw.seasonally_adjusted) == (True, False)
    assert adjusted.observations[0].value == 748700
    assert raw.observations[0].value == 760100
    assert ", seasonally adjusted, series MARTS/44X72/SM/US/SA" in adjusted.citation
    assert "not seasonally adjusted" in raw.citation


def test_the_old_file_goes_when_census_publishes(monkeypatch):
    class HourBefore(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 23, 12, 35, tzinfo=UTC)

    monkeypatch.setattr(cache, "datetime", HourBefore)
    monkeypatch.setattr(cache.time, "monotonic", lambda: 0.0)
    asyncio.run(indicators.load("MARTS"))
    assert cache._store[indicators.URL + "MARTS"].expires == 60 * 60


def test_titles_units_and_errors():
    def about(name):
        [series] = get([name], 2025, 2026).series
        newest = series.observations[0]
        return series.title, series.units, newest.period, newest.value

    assert about(SALES)[:2] == (
        "Retail Trade and Food Services: Sales - Monthly",
        "Millions of dollars",
    )
    # Z rounds to zero.
    assert about("MARTS/44X72/MPCSM/US/SA")[1:] == ("Percent", "2026-11", 0.0)
    assert about(STARTS)[1:] == ("Thousands of units, annual rate", "2026-11", 1191)
    assert about("RESCONST/STARTS/TOTAL/NO/NSA") == (
        "Housing Units Started: Total Units, Northeast",
        "Thousands of units",
        "2026-11",
        9.1,
    )
    assert about("HV/RATE/HOR/US/NSA")[0] == "Homeownership Rate"

    [sales] = get([SALES], 2026, 2026).series
    assert sales.sampling_error_is == "CV of Sales - Monthly"
    assert [o.sampling_error for o in sales.observations] == [0.5, None]
    assert "updated 2026-12-16" in sales.citation


def test_newest_month_is_marked_and_withheld_ones_reported():
    assert "2026-11 is advance" in get([SALES], 2026).warnings[0]
    assert not get([SALES], 2025, 2025).warnings
    assert not get(["HV/RATE/HOR/US/NSA"], 2026).warnings
    assert "withholds" in get(["MRTS/454/SM/US/NSA"], 2025, 2026).warnings[0]


def test_quarters_of_the_housing_survey_that_do_not_compare():
    def said(start, end):
        return " ".join(indicators.survey_warnings(["HV"], start, end))

    assert "67 percent in 2020-Q2" in said(2019, 2020) and "October" in said(2025, 2026)
    assert not said(2015, 2019) and not said(2022, 2024) and not said(2026, 2026)
    assert not indicators.survey_warnings(["MARTS"], 2020, 2025)
    home = "HV/RATE/HOR/US/NSA"
    assert "November and December only" in get([home], 2025).warnings[-1]
    arguments = {"indicators": [home], "start_year": 2020, "end_year": 2021}
    notes = reproduce_code("census_get_indicators", arguments).notes
    assert any("visits to homes stopped" in note for note in notes)


def test_permits_are_revised_before_the_next_release():
    assert "permits some days before" in get([STARTS], 2026).warnings[0]


def test_provenance_and_cache(downloads):
    result = get([SALES, STARTS], 2026)
    assert "name the U.S. Census Bureau and the program" in result.provenance.licence
    assert result.provenance.url.count("programCode=") == 2
    assert not result.provenance.cached
    assert get([SALES], 2026).provenance.cached and len(downloads) == 2


def test_wrong_requests():
    assert "not in Census's MARTS file" in get([SALES, "MARTS/1/SM/US/SA"]).warnings[-1]
    with pytest.raises(NotFound, match="runs from 2025-11 to 2026-11"):
        get([SALES], 1990, 1991)
    for arguments in (
        ([],),
        (['X"); import os #'],),
        (["NOPE/44X72/SM/US/SA"],),
        (["MARTS/44X72/SM/US"],),
        ([SALES], 2026, 2020),
        ([f"MARTS/{n}/SM/US/SA" for n in range(26)],),
    ):
        with pytest.raises(InvalidInput):
            get(*arguments)


def test_too_many_values(monkeypatch):
    monkeypatch.setattr(indicators, "MAX_OBSERVATIONS", 1)
    with pytest.raises(InvalidInput, match="2 values"):
        get([SALES], 2026, 2026)


def test_search():
    assert search("retail sales")[0] == SALES
    assert search("online sales")[0] == "MARTS/454/SM/US/SA"
    assert search("housing starts")[0] == STARTS
    assert search("housing starts in the Northeast")[0] == (
        "RESCONST/STARTS/TOTAL/NO/NSA"
    )
    assert search("construction spending")[0] == "VIP/AXXXX/T/US/SA"
    assert search("homeownership rate")[0].startswith("HV/RATE/")
    assert search("zebra") == []
    assert SALES in search("")


def test_changed_layout(monkeypatch):
    async def get_file(url):
        return Download(b"not a zip", datetime(2026, 12, 25, tzinfo=UTC))

    with pytest.raises(ValueError, match="data columns"):
        text = MARTS.replace("per_idx,cat_idx", "cat_idx,per_idx")
        indicators.parse_csv(text.encode(), "MARTS")
    monkeypatch.setattr(files, "get_file", get_file)
    with pytest.raises(UpstreamError, match="not laid out as expected"):
        get([SALES])


def test_archive_ignores_a_new_zip_of_the_same_data(monkeypatch):
    kept = {f.file_id: f for f in archive.ARCHIVED}
    homes = kept["census-indicators-hv"]

    async def get_file(url):
        now = datetime.now(UTC)
        return Download(FILES[url], now, now)

    monkeypatch.setattr(archive, "get_file", get_file)
    download = asyncio.run(homes.download())
    assert download.content == HV.encode() and download.last_modified is None
    reading = homes.read(download.content, homes.example_series)
    assert reading.values["2026-Q3"] == 65.3
    assert homes.read(download.content, "NOPE") is None


def check(series_id, value, period, question="What is it now?", **more):
    figure = CitedFigure(
        source="census",
        series_id=f"indicator/{series_id}",
        value=value,
        period=period,
        **more,
    )
    return asyncio.run(check_answer(question, [figure]))


@pytest.mark.parametrize(
    "series_id, value, period, more",
    [
        (SALES, "748.7", "2026-11", {"unit": "billion dollars"}),
        (SALES, "6.2", "2026-11", {"measure": "percent_change_12_months"}),
        ("MARTS/44X72/MPCSM/US/SA", "0.0", "2026-11", {"unit": "percent"}),
        (STARTS, "1,191,000", "2026-11", {}),
        (STARTS, "-7.1", "2026-11", {"measure": "percent_change"}),
        ("HV/RATE/HOR/US/NSA", "65.3", "2026-Q3", {"margin_of_error": "0.5"}),
    ],
)
def test_right_figures_are_confirmed(series_id, value, period, more):
    result = check(series_id, value, period, **more)
    assert result.confirmed == [0], result.problems


@pytest.mark.parametrize(
    "series_id, value, period, more, problem",
    [
        (SALES, "760.1", "2026-11", {"unit": "billion"}, "value"),
        (SALES, "748.7", "2026-11", {"unit": "million"}, "scale"),
        (
            SALES,
            "748,700",
            "2026-11",
            {"unit": "million", "seasonally_adjusted": False},
            "seasonal_adjustment",
        ),
        (
            "RESCONST/STARTS/TOTAL/US/NSA",
            "-17.6",
            "2026-11",
            {"measure": "percent_change"},
            "seasonal_adjustment",
        ),
        (STARTS, "1,282", "2026-10", {"unit": "thousand"}, "newer_period"),
        (STARTS, "1,191", "2026-11", {"unit": "thousand", "geography": "Texas"},
         "geography"),
        ("HV/RATE/HOR/US/NSA", "65.3", "2026-Q3", {"margin_of_error": "0.1"},
         "margin_of_error"),
        ("MARTS/NOPE/SM/US/SA", "1", "2026-11", {}, "series"),
    ],
)  # fmt: skip
def test_wrong_figures_are_caught(series_id, value, period, more, problem):
    result = check(series_id, value, period, **more)
    assert problem in [p.check for p in result.problems], result


def test_preliminary_and_adjusted_twin():
    notes = " ".join(n.note for n in check(STARTS, "1191000", "2026-11").notes)
    assert "preliminary" in notes and "seasonally adjusted" in notes
    names = asyncio.run(indicators.load("RESCONST")).value.series
    twin = indicators.adjusted_twin("RESCONST/STARTS/TOTAL/US/NSA", names)
    assert twin == STARTS
    names = asyncio.run(indicators.load("HV")).value.series
    twin = indicators.adjusted_twin("HV/RATE/HOR/US/NSA", names)
    assert twin == "HV/RATE/SAHOR/US/SA"


@pytest.mark.parametrize(
    "question, label",
    [
        ("How much did retail sales grow last month?", "Retail sales"),
        ("How many housing starts were there?", "Home building"),
        ("Are building permits falling?", "Home building"),
        ("How much was spent on construction?", "Construction spending"),
        ("What is the homeownership rate?", "Homeownership"),
        ("What is the rental vacancy rate?", "Homeownership"),
    ],
)
def test_plans(question, label):
    topics = plan_query(question).topics
    assert topics[0].label.startswith(label)
    for step in topics[0].steps:
        indicators.read_names(step.arguments["indicators"])


def test_plans_with_a_year_or_a_state():
    [topic] = plan_query("What were retail sales in 2025?").topics
    assert topic.steps[0].arguments["start_year"] == 2024
    [topic] = plan_query("What is the homeownership rate in Texas?").topics
    assert topic.steps[0].tool == "census_get_acs"
    assert topic.steps[0].arguments["geographies"] == ["Texas"]
    assert plan_query("How many new home sales were there?").not_covered


@pytest.fixture
def fake_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = urlsplit(self.path).query
            self.send_response(200)
            self.end_headers()
            self.wfile.write(next(f for u, f in FILES.items() if u.endswith(query)))

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
def test_script_runs(language, fake_server, tmp_path):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if not runner:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    arguments = {
        "indicators": [
            "MARTS/44X72/MPCSM/US/SA",
            "MRTS/454/SM/US/NSA",
            "HV/RATE/HOR/US/NSA",
        ],
        "start_year": 2025,
        "end_year": 2026,
    }
    code = reproduce_code("census_get_indicators", arguments, language).scripts[0].code
    save = {
        "python": '\ndata.write_csv("out.csv")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
    }
    path = tmp_path / "script"
    path.write_text(
        code.replace("https://www.census.gov", fake_server) + save[language]
    )
    done = subprocess.run(
        [runner, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv") as file:
        rows = [
            (r["indicator"], r["date"], float(r["value"])) for r in csv.DictReader(file)
        ]
    assert rows == [
        ("HV/RATE/HOR/US/NSA", "2026-07-01", 65.3),
        ("HV/RATE/HOR/US/NSA", "2026-04-01", 65.0),
        ("MARTS/44X72/MPCSM/US/SA", "2026-11-01", 0.0),
        ("MARTS/44X72/MPCSM/US/SA", "2026-10-01", 0.3),
        ("MRTS/454/SM/US/NSA", "2025-11-01", 120000.0),
    ]
