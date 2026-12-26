"""Offline tests of the air quality index, from EPA's yearly files."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from epa_files import LIST, ROWS, SERVED, zipped

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.calc.adjust import calc_per_person
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.epa import air, files
from unitedstats.epa.constants import FILE_LIST, FOLDER
from unitedstats.epa.places import read_place
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

LA = "Los Angeles-Long Beach-Anaheim, CA"


@pytest.fixture(autouse=True)
def served(monkeypatch):
    cache.clear()
    content = dict(SERVED)

    async def get(url):
        return Download(content[url], datetime(2026, 12, 25, tzinfo=UTC))

    monkeypatch.setattr(files, "get_file", get)
    yield content
    cache.clear()


def run(coroutine):
    return asyncio.run(coroutine)


def says(result, text):
    return any(text in warning for warning in result.warnings)


def test_a_metro_area_by_the_name_of_its_city():
    result = run(air.get_air_quality(["Los Angeles"]))
    assert [row.year for row in result.rows] == [2025, 2024, 2023]
    assert result.rows[0].model_dump() == {
        "place": LA,
        "level": "metro",
        "cbsa_code": "31080",
        "year": 2025,
        "days_with_aqi": 365,
        "good_days": 39,
        "moderate_days": 227,
        "unhealthy_for_sensitive_days": 67,
        "unhealthy_days": 31,
        "very_unhealthy_days": 1,
        "hazardous_days": 0,
        "days_over_100": 99,
        "percent_good": 10.7,
        "median_aqi": 74,
        "percentile_90_aqi": 147,
        "max_aqi": 201,
        "main_pollutant_days": {"NO2": 6, "Ozone": 193, "PM2.5": 151, "PM10": 15},
    }
    assert result.data_as_of == "2026-06-25"
    assert "AQI by CBSA, 2023-2025, file of 2026-06-25" in result.citation
    assert says(result, "not an average of the air") and says(result, "today's index")
    assert not says(result, "not complete") and not says(result, "from 1999 to 2001")


@pytest.mark.parametrize(
    "name, label",
    [
        ("Anaheim, CA", LA),
        ("31080", LA),
        ("Los Angeles County, California", "Los Angeles County, California"),
        ("harris county, tx", "Harris County, Texas"),
        ("Washington, DC", "Washington-Arlington-Alexandria, DC-VA-MD-WV"),
        ("District of Columbia", "District of Columbia"),
        ("Baltimore County, MD", "Baltimore County, Maryland"),
        ("Baltimore City, MD", "Baltimore City, Maryland"),
        ("Anchorage Municipality, Alaska", "Anchorage Municipality, Alaska"),
        ("Richmond City, Virginia", "Richmond City, Virginia"),
        # Two names that EPA's files have garbled.
        ("Cañon City, CO", "Cañon City, CO"),
        ("Mayaguez Municipio, PR", "Mayagüez Municipio, Puerto Rico"),
        # Also a part of "Lafayette-West Lafayette, IN".
        ("Lafayette, LA", "Lafayette, LA"),
        ("Portland, Maine", "Portland-South Portland, ME"),
        ("Newark, New Jersey", "New York-Newark-Jersey City, NY-NJ-PA"),
    ],
)
def test_places(name, label):
    assert run(air.get_air_quality([name], 2025, 2025)).rows[0].place == label
    # The name in a result finds the same place again.
    assert run(air.get_air_quality([label], 2025, 2025)).rows[0].place == label


@pytest.mark.parametrize(
    "name", ["Louisville/Jefferson County, KY-IN", "St. Louis, MO"]
)
def test_metro_areas_that_look_like_something_else(name):
    assert read_place(name).level == "metro"
    assert read_place("Saint Louis, Missouri").key == "st louis"


@pytest.mark.parametrize(
    "arguments, error, words",
    [
        ((["Portland"],), InvalidInput, "Portland-Vancouver-Hillsboro, OR-WA"),
        ((["Texas"],), InvalidInput, "epa_rank_air_quality"),
        ((["United States"],), InvalidInput, "no air quality index for"),
        ((["Houston, Mexico"],), InvalidInput, "not a state"),
        ((["Loving County, Texas"],), NotFound, "does not mean that its air was clean"),
        ((["Harris, Texas"],), NotFound, "needs the word County"),
        ((["Houston, TX"], 1970, 1975), NotFound, "1980 to 2025"),
        ((["Houston, TX"], 2025, 2024), InvalidInput, "after"),
        (([],), InvalidInput, "at least one"),
    ],
)
def test_what_it_cannot_answer(arguments, error, words):
    with pytest.raises(error, match=words):
        run(air.get_air_quality(*arguments))


def test_the_newest_year_is_given_only_if_asked_and_said_to_be_incomplete():
    county = ["Harris County, Texas"]
    assert run(air.get_air_quality(county)).rows[0].year == 2025
    result = run(air.get_air_quality(county, 2025))
    assert [row.year for row in result.rows] == [2026, 2025]
    assert result.rows[0].days_with_aqi == 91
    assert says(result, "2026 is not complete")


def test_a_year_is_complete_only_when_its_file_is_of_the_next_may():
    early = LIST.replace(
        "cbsa_2025.zip,498,14,2026-06-25", "cbsa_2025.zip,498,14,2026-04-30"
    )
    listing = files.parse_list(early.encode(), "metro")
    assert listing.newest_complete == 2024
    assert files.parse_list(LIST.encode(), "metro").newest_complete == 2025


def test_few_days_no_monitor_and_other_monitors():
    result = run(air.get_air_quality(["Cañon City, CO"], 1999, 2025))
    assert says(result, "2023 (163), 1999 (59) than in its fullest year (362)")
    assert says(result, "from 1999 to 2001")
    result = run(air.get_air_quality(["Mayaguez Municipio, Puerto Rico"], 2024))
    assert says(result, "No monitor reported from Mayagüez Municipio") and says(
        result, "2026"
    )
    assert says(run(air.get_air_quality(["Phoenix, AZ"])), "say 'over 500'")


def test_many_places_give_the_newest_year_alone():
    places = ["Houston, TX", "Phoenix, AZ", LA, "Harris County, Texas"]
    result = run(air.get_air_quality(places))
    assert [(r.place[:7], r.year) for r in result.rows][-1] == ("Harris ", 2025)
    assert len(result.rows) == 4
    assert "by CBSA" in result.citation and "by County" in result.citation


def test_ranking():
    result = run(air.rank_air_quality(limit=3))
    assert [(r.rank, r.place, r.days_over_100) for r in result.rows] == [
        (1, LA, 99),
        (2, "Phoenix-Mesa-Scottsdale, AZ", 56),
        (3, "Houston-The Woodlands-Sugar Land, TX", 46),
    ]
    assert says(result, "EPA does not rank places")
    best = run(air.rank_air_quality(measure="percent_good", order="best", limit=1))
    assert best.rows[0].place == "Cañon City, CO"
    lowest = run(air.rank_air_quality(measure="median_aqi", order="best", limit=1))
    assert lowest.rows[0].median_aqi == 23


def test_ranking_leaves_out_places_with_few_days():
    result = run(air.rank_air_quality("county", None, 2025, limit=100))
    names = [row.place for row in result.rows]
    assert "Mayagüez Municipio, Puerto Rico" not in names
    assert result.places_left_out == 1 and says(result, "fewer than 274 days")
    # Nor monitors abroad.
    assert not any("SONORA" in name for name in names)


def test_ranking_of_a_state():
    result = run(air.rank_air_quality("county", "MD", 2025))
    assert [r.place for r in result.rows] == [
        "Baltimore County, Maryland",
        "Baltimore City, Maryland",
    ]
    # A metro area counts for each of its states.
    assert run(air.rank_air_quality("metro", "Virginia")).rows[0].cbsa_code == "47900"
    with pytest.raises(NotFound, match="no county of Ohio"):
        run(air.rank_air_quality("county", "Ohio"))
    with pytest.raises(NotFound, match="not for 1970"):
        run(air.rank_air_quality(year=1970))
    with pytest.raises(InvalidInput, match="limit"):
        run(air.rank_air_quality(limit=0))


def test_ties_share_a_rank_and_a_cut_one_is_said(served):
    rows = ROWS["cbsa_2025"].replace(",37,282,35,11,", ",37,272,45,11,")
    served[f"{FOLDER}/annual_aqi_by_cbsa_2025.zip"] = zipped("cbsa_2025", rows)
    assert [r.rank for r in run(air.rank_air_quality(limit=3)).rows] == [1, 2, 2]
    assert says(run(air.rank_air_quality(limit=2)), "1 more metro areas have the same")


@pytest.mark.parametrize(
    "url, content",
    [
        (FILE_LIST, b"Name,Date\nx,2026-06-25\n"),
        (FILE_LIST, b"Filename,Rows,Size,Created\n"),
        (f"{FOLDER}/annual_aqi_by_cbsa_2025.zip", b"<html></html>"),
        (f"{FOLDER}/annual_aqi_by_cbsa_2025.zip", zipped("cbsa_2025", "")),
        (
            f"{FOLDER}/annual_aqi_by_cbsa_2025.zip",
            zipped("cbsa_2025", ROWS["cbsa_2024"]),
        ),
    ],
)
def test_files_with_another_layout(served, url, content):
    served[url] = content
    with pytest.raises(UpstreamError, match="EPA's"):
        run(air.rank_air_quality())


def test_check_answer():
    figures = [
        ("aqi/days_over_100/Los Angeles, CA", "2025", "99", "days", None),
        ("aqi/days_over_100/Los Angeles, CA", "2025", "135", "days", "value"),
        ("aqi/median_aqi/Harris County, Texas", "2025", "62", None, None),
        ("aqi/percent_good/Los Angeles, CA", "2025", "10.7", "percent", None),
        ("aqi/max_aqi/Phoenix, AZ", "2025", "1,215", "AQI", None),
    ]
    result = run(
        check_answer(
            "How was the air in 2025?",
            [
                CitedFigure(source="epa", series_id=s, period=p, value=v, unit=u)
                for s, p, v, u, _ in figures
            ],
        )
    )
    wrong = {p.figure: p.check for p in result.problems}
    assert wrong == {i: f[4] for i, f in enumerate(figures) if f[4]}
    assert result.confirmed == [0, 2, 3, 4]


def test_check_answer_says_when_a_year_is_incomplete_or_old():
    series = "aqi/good_days/Harris County, Texas"

    def answer(period, value):
        figure = CitedFigure(source="epa", series_id=series, period=period, value=value)
        return run(check_answer("Good days in Houston now?", [figure]))

    notes = [note.note for note in answer("2026", 27).notes]
    assert any("2026 is not over: it covers 91 days" in note for note in notes)
    assert [p.check for p in answer("2024", 50).problems] == ["newer_period"]


@pytest.mark.parametrize("series_id", ["aqi/ozone/Houston, TX", "aqi/max_aqi", "x/y/z"])
def test_check_answer_explains_a_wrong_id(series_id):
    figure = CitedFigure(source="epa", series_id=series_id, period="2025", value=1)
    assert run(check_answer("Air?", [figure])).confirmed == []


@pytest.mark.parametrize("measure", ["good_days", "max_aqi", "percent_good"])
def test_no_amount_per_person(measure):
    with pytest.raises(InvalidInput, match="not a total"):
        run(calc_per_person("epa", f"aqi/{measure}/Harris County, Texas"))


GET, RANK = "epa_get_air_quality", "epa_rank_air_quality"


@pytest.mark.parametrize(
    "question, steps",
    [
        ("What is the air quality in Los Angeles?", {GET: {"places": ["Los Angeles"]}}),
        (
            "Air pollution in Harris County, Texas in 2023",
            {
                GET: {
                    "places": ["Harris County, Texas"],
                    "start_year": 2023,
                    "end_year": 2023,
                }
            },
        ),
        ("Smog in Washington, DC", {GET: {"places": ["Washington, DC"]}}),
        ("Which city has the worst air quality?", {RANK: {}}),
        (
            "How poor is air quality in Ohio?",
            {RANK: {"level": "county", "state": "Ohio"}},
        ),
        (
            "Cities with the cleanest air in Texas in 2024",
            {
                RANK: {
                    "year": 2024,
                    "measure": "percent_good",
                    "order": "best",
                    "state": "Texas",
                }
            },
        ),
    ],
)
def test_plans(question, steps):
    plan = plan_query(question)
    assert {s.tool: s.arguments for t in plan.topics for s in t.steps} == steps
    assert not plan.not_covered


def test_emissions_are_still_not_covered():
    plan = plan_query("How large are greenhouse gas emissions?")
    assert [gap.label for gap in plan.not_covered] == ["Greenhouse gas emissions"]
    assert not plan.topics


@pytest.fixture
def fake_server():
    pages = {url.removeprefix(FOLDER): content for url, content in SERVED.items()}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(pages[self.path])))
            self.end_headers()
            self.wfile.write(pages[self.path])

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


COLUMNS = ("code", "year", "days_with_aqi", "days_over_100", "percent_good", "max_aqi")


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments, length, expected",
    [
        (
            GET,
            {
                "places": ["Anaheim, CA", "Harris County, Texas", "38060"],
                "start_year": 2024,
                "end_year": 2025,
            },
            6,
            (31080, 2025, 365, 99, 10.7, 201),
        ),
        (
            GET,
            {"places": ["Cañon City, CO", "Lafayette, LA"], "start_year": 1999},
            8,
            (15860, 1999, 59, 0, 96.6, 85),
        ),
        (RANK, {"limit": 3}, 3, (31080, 2025, 365, 99, 10.7, 201)),
        (
            RANK,
            {"level": "county", "state": "MD", "measure": "percent_good", "year": 2024},
            2,
            ("", 2024, 366, 5, 65.6, 115),
        ),
    ],
)
def test_script_runs(
    fake_server, tmp_path, language, tool, arguments, length, expected
):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if not runner:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    save = {
        "python": '\ndata.write_csv("out.csv")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE, na = "")\n',
    }
    path = tmp_path / "script"
    path.write_text(code.replace(FOLDER, fake_server) + save[language], "ascii")
    done = subprocess.run(
        [runner, str(path)],
        check=False,
        cwd=tmp_path,
        env={
            **os.environ,
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr

    def plain(value):
        try:
            return float(value)
        except ValueError:
            return value

    with open(tmp_path / "out.csv", encoding="utf-8", errors="replace") as file:
        rows = [tuple(plain(row[c]) for c in COLUMNS) for row in csv.DictReader(file)]
    assert len(rows) == length
    assert tuple(map(plain, expected)) in rows


def test_scripts_refuse_what_the_tool_refuses():
    with pytest.raises(InvalidInput, match="not a state"):
        reproduce_code(GET, {"places": ['x, y"\nimport os']})
    with pytest.raises(InvalidInput, match="not a state"):
        reproduce_code(RANK, {"state": '"; import os'})
