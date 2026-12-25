"""Offline tests on small files in the layout of NOAA's."""

import asyncio
import csv
import math
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import noaa_files
import pytest

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core import cache
from unitedstats.core.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.noaa import archive, client, constants, places, tools
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(autouse=True)
def fake_files(monkeypatch):
    cache.clear()
    monkeypatch.setattr(client, "get_file", noaa_files.get_file)
    monkeypatch.setattr(archive, "get_file", noaa_files.get_file)
    yield
    cache.clear()


def climate(*names, **arguments):
    return asyncio.run(tools.noaa_get_climate(list(names), **arguments))


def rank(**arguments):
    return asyncio.run(tools.noaa_rank_places(**arguments))


def test_months_by_default():
    result = climate("texas", "TX")
    (texas,) = result.places
    assert (texas.place_id, texas.base_years) == ("TX", "1901-2000")
    # December 2026 is not published, so the newest is November.
    assert [o.period for o in texas.observations][::12] == ["2026-11", "2025-11"]
    newest = texas.observations[0]
    # November: 50 + 2 x 0.8 + 13.1. The normal is the middle of 1901-2000.
    assert newest.value == 64.7
    assert newest.normal == 57.2
    assert newest.departure == 7.5
    assert (newest.rank_highest, newest.rank_lowest) == (1, 132)
    assert newest.years_ranked == 132 and not newest.tied
    assert newest.percent_of_normal is None
    assert "climdiv-tmpcst-v1.0.0-20261207" in result.citation
    assert not result.provenance[0].cached
    assert climate("TX").provenance[0].cached


def test_seasons_take_the_year_they_end_in():
    winter = climate("Texas", span="winter", start_year=1895, end_year=1896)
    # The winter of 1895 would need December 1894.
    assert [o.period for o in winter.places[0].observations] == ["1896"]
    # December 1895 at 50.8, January 1896 at 50.1, February at 50.9.
    assert winter.places[0].observations[0].value == 50.6
    assert winter.covers == "December of the year before to February"


def test_unfinished_year_is_not_given():
    year = climate("Texas", span="year").places[0].observations
    assert year[0].period == "2025" and len(year) == 10
    to_date = climate("Texas", span="year_to_date")
    assert to_date.places[0].observations[0].period == "2026"
    assert to_date.covers == "January to November"


def test_nation_keeps_hundredths():
    result = climate("US", span="fall")
    raw = [noaa_files.nation(2026, m) for m in (9, 10, 11)]
    expected = math.floor(sum(raw) / 3 + 0.5) / 100
    assert result.places[0].observations[0].value == expected
    assert client.CONTIGUOUS in result.warnings


def test_ties_and_other_base_years():
    result = climate("Hawaii", "Alaska", month=7)
    hawaii, alaska = result.places
    assert hawaii.base_years == "1991-2020" and alaska.base_years == "1925-2000"
    first = hawaii.observations[0]
    assert (first.rank_highest, first.rank_lowest, first.tied) == (1, 1, True)
    assert any("different base years" in w for w in result.warnings)


def test_negative_values_are_not_missing():
    january = climate("Alaska", month=1, start_year=1925, end_year=1925)
    assert january.places[0].observations[0].value == -12.0


def test_precipitation_adds_up():
    result = climate("Texas", measure="precipitation", span="spring")
    newest = result.places[0].observations[0]
    total = sum(noaa_files.rain(2026, m) for m in (3, 4, 5))
    assert newest.value == total / 100 and result.units == "inches"
    assert newest.percent_of_normal == pytest.approx(
        100 * newest.value / newest.normal, abs=0.051
    )


@pytest.mark.parametrize(
    "text, fips",
    [
        ("Harris County, Texas", "48201"),
        ("harris county, tx", "48201"),
        ("Harris, TX", "48201"),
        ("48203", "48203"),
        ("Baltimore city, Maryland", "24510"),
        ("Washington, DC", "11001"),
        ("District of Columbia", "11001"),
        ("Fairfield County, CT", "09001"),
    ],
)
def test_counties(text, fips):
    assert climate(text).places[0].place_id == fips


def test_a_state_and_a_county_together():
    result = climate("Texas", "48201")
    assert [p.name for p in result.places] == ["Texas", "Harris County, Texas"]
    assert len(result.provenance) == 2


def test_unknown_places():
    with pytest.raises(NotFound, match="Baltimore County, Maryland; Baltimore city"):
        climate("Baltimore, MD")
    with pytest.raises(NotFound, match="not cities"):
        climate("Springfield")
    with pytest.raises(NotFound, match="no county 72001"):
        places.county_code("72001")


def test_wrong_arguments():
    for arguments, match in [
        ({"span": "fall", "month": 9}, "Leave month out"),
        ({"month": 13}, "1 to 12"),
        ({"start_year": 2020, "end_year": 2010}, "after"),
    ]:
        with pytest.raises(InvalidInput, match=match):
            climate("TX", **arguments)
    with pytest.raises(InvalidInput, match="Give 1 to"):
        climate(" ")
    with pytest.raises(NotFound, match="1895-01 to 2026-11"):
        climate("TX", end_year=1890)
    with pytest.raises(InvalidInput, match="over the limit"):
        climate("TX", "MD", start_year=1895)


def test_rank_states():
    result = rank()
    assert result.period == "2026-11" and result.places_ranked == 4
    assert [r.place_id for r in result.rows] == ["TX", "AK", "HI", "MD"]
    # Texas and Alaska, and Hawaii, where every year ties.
    assert result.places_at_record_high == 3 and result.places_at_record_low == 2
    assert result.united_states.years_ranked == 132
    coldest = rank(order="lowest", rank_by="value", span="year", limit=1)
    assert coldest.period == "2025" and coldest.rows[0].place_id == "AK"


def test_rank_counties():
    everywhere = rank(level="county", rank_by="value", month=7)
    assert everywhere.places_ranked == 6
    assert "11001" in {r.place_id for r in everywhere.rows}
    maryland = rank(level="county", state="MD", span="summer")
    assert [r.place_id for r in maryland.rows] == ["24005", "24510"]
    texas = rank(level="county", state="Texas", year=2020, month=1)
    assert texas.period == "2020-01" and texas.rows[0].name == "Harris County, Texas"


def test_wrong_rankings():
    for arguments, match in [
        ({"state": "TX"}, "level county"),
        ({"rank_by": "percent_of_normal"}, "precipitation only"),
        ({"year": 2020}, "Give the month"),
        ({"limit": 0}, "limit"),
        ({"level": "county", "state": "Paris"}, "not a state"),
    ]:
        with pytest.raises(InvalidInput, match=match):
            rank(**arguments)
    with pytest.raises(NotFound, match="December 2026"):
        rank(month=12, year=2026)


def test_changed_files_are_noticed(monkeypatch):
    good = noaa_files.lines("0410", 1895, noaa_files.warming(5000)).encode()
    for bad in (
        b"",
        good.replace(b"0410021950", b"0410021951"),
        good.replace(b"041002", b"041027"),
        good[:80],
        b"<p>moved</p>",
    ):
        with pytest.raises(UpstreamError, match="layout"):
            client.parse(bad, "average_temperature", False)

    monkeypatch.setitem(
        constants.MEASURES,
        "average_temperature",
        constants.MEASURES["average_temperature"]._replace(file="gone"),
    )
    with pytest.raises(UpstreamUnavailable, match="replacing"):
        climate("TX")


def test_half_up_is_exact():
    assert client.half_up(5, 2, 1) == 3
    assert client.half_up(-5, 2, 1) == -2
    assert client.half_up(6450, 1, 10) == 6450
    assert client.half_up(6455, 1, 10) == 6460


def test_archive_reads_a_copy():
    file = archive.ARCHIVED[0]
    content = asyncio.run(file.download()).content
    assert file.read(content, file.example_series).values["2026-11"] == (
        noaa_files.nation(2026, 11) / 100
    )
    assert file.read(content, "TX").values["1895-01"] == 50.0
    assert "2026-12" not in file.read(content, "TX").values
    assert file.read(content, "Paris") is None and file.read(content, "OH") is None


def check(series_id, value, period, question="In 2026?", geography=None):
    figure = CitedFigure(
        source="noaa",
        series_id=series_id,
        value=value,
        period=period,
        geography=geography,
    )
    return asyncio.run(check_answer(question, [figure]))


def test_check_answer():
    for series_id, value in [
        ("average_temperature/month/Texas", "64.7"),
        ("average_temperature/month/Texas", "65"),
        ("average_temperature-departure/month/TX", "7.5"),
        ("average_temperature/month/Harris County, Texas", "69.7"),
    ]:
        assert check(series_id, value, "2026-11").confirmed == [0]
    region = check(
        "average_temperature/month/Southwest region", "1", "2026-11", geography="Texas"
    )
    assert "geography" in [p.check for p in region.problems]
    wrong = check("average_temperature/month/Texas", "57.2", "2026-11")
    assert wrong.problems[0].check == "value" and "64.7" in wrong.problems[0].problem
    for series_id in (
        "heat/month/Texas",
        "average_temperature/decade/Texas",
        "average_temperature-percent_of_normal/month/Texas",
        "average_temperature/Texas",
    ):
        assert check(series_id, "1", "2026-11").problems[0].check == "series"


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        (
            "Was 2025 the warmest year on record in the US?",
            "noaa_get_climate",
            {"places": ["US"], "span": "year", "start_year": 2025, "end_year": 2025},
        ),
        (
            "How much rain fell in Texas in July 2026?",
            "noaa_get_climate",
            {
                "places": ["Texas"],
                "measure": "precipitation",
                "span": "month",
                "month": 7,
                "start_year": 2026,
                "end_year": 2026,
            },
        ),
        (
            "Which states had their hottest summer in 2026?",
            "noaa_rank_places",
            {"span": "summer", "year": 2026},
        ),
        (
            "What was the driest county in Texas last fall?",
            "noaa_rank_places",
            {
                "measure": "precipitation",
                "span": "fall",
                "level": "county",
                "state": "Texas",
                "order": "lowest",
            },
        ),
    ],
)
def test_plans_run(question, tool, arguments):
    plan = plan_query(question)
    (step,) = [s for t in plan.topics for s in t.steps if s.tool.startswith("noaa")]
    assert (step.tool, step.arguments) == (tool, arguments)
    assert "are national" not in " ".join(plan.guidance)
    if arguments.get("measure") != "precipitation":
        asyncio.run(getattr(tools, tool)(**step.arguments))


def test_forecasts_and_drought_are_not_covered():
    assert plan_query("Is there a drought in Texas?").not_covered
    assert plan_query("What is the weather forecast?").not_covered


CASES = [
    ("noaa_get_climate", {"places": ["Texas", "US", "AK"]}),
    ("noaa_get_climate", {"places": ["HI", "48201"], "month": 7}),
    ("noaa_get_climate", {"places": ["MD", "DC"], "span": "winter", "end_year": 1950}),
    ("noaa_get_climate", {"places": ["US", "Southwest region"], "span": "year"}),
    (
        "noaa_get_climate",
        {"places": ["TX"], "measure": "precipitation", "span": "year_to_date"},
    ),
    ("noaa_rank_places", {}),
    ("noaa_rank_places", {"level": "county", "span": "year", "rank_by": "value"}),
    (
        "noaa_rank_places",
        {"level": "county", "state": "MD", "order": "lowest", "year": 1990, "month": 2},
    ),
    (
        "noaa_rank_places",
        {"measure": "precipitation", "rank_by": "percent_of_normal", "span": "fall"},
    ),
]


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            content = noaa_files.files().get(self.path.strip("/"))
            self.send_response(200 if content else 404)
            self.end_headers()
            self.wfile.write(content or b"")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool, arguments", CASES)
def test_scripts_match_the_tool(tool, arguments, language, server, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    path = tmp_path / "script"
    path.write_text(code.replace(constants.FILES, server) + SAVE[language])
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    wanted = flat(asyncio.run(getattr(tools, tool)(**arguments)))
    assert len(rows) == len(wanted)
    for row, expected in zip(rows, wanted, strict=True):
        for name, value in expected.items():
            assert same(row[name], value), (name, row, expected)


def flat(result):
    if hasattr(result, "rows"):
        found = [r.model_dump(exclude={"name", "tied"}) for r in result.rows]
    else:
        found = [
            {"place_id": p.place_id, **o.model_dump(exclude={"tied"})}
            for p in sorted(result.places, key=lambda p: p.place_id)
            for o in p.observations
        ]
    if result.measure != "precipitation":
        for row in found:
            del row["percent_of_normal"]
    return found


def same(text, value):
    if value is None:
        return text == "NA"
    if isinstance(value, str):
        return text == value
    return math.isclose(float(text), value, abs_tol=1e-6)


def test_scripts_take_no_free_text():
    for place in ("Harris County, Texas", '"); import os #', "4820１"):
        with pytest.raises(InvalidInput, match="FIPS"):
            reproduce_code("noaa_get_climate", {"places": [place]})
