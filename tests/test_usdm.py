"""Offline tests on rows copied from the Drought Monitor's data service."""

import asyncio
import csv
import math
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import usdm_files

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.usdm import client, constants, places, tools

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
asked: list[str] = []


@pytest.fixture(autouse=True)
def fake_service(monkeypatch):
    async def get_page(url):
        asked.append(url)
        content = usdm_files.answer(url).encode("utf-8")
        return Download(content, datetime(2026, 12, 25, 15, tzinfo=UTC))

    asked.clear()
    monkeypatch.setattr(client, "get_page", get_page)
    monkeypatch.setattr(client, "today", lambda: date(2026, 12, 25))


def get(*names, **arguments):
    return asyncio.run(tools.usdm_get_drought(list(names) or None, **arguments))


def rank(**arguments):
    return asyncio.run(tools.usdm_rank_places(**arguments))


def test_both_national_figures_by_default():
    result = get()
    whole, lower = result.places
    assert (whole.place_id, lower.place_id) == ("US", "CONUS")
    # drought.gov had 27.15% and 32.44% for this map.
    assert whole.weeks[0].map_date == lower.weeks[0].map_date == "2026-12-22"
    assert whole.weeks[0].values["d1_or_worse"] == 27.15
    assert lower.weeks[0].values["d1_or_worse"] == 32.44
    assert [w.map_date for w in whole.weeks][-1] == "2026-12-01"
    assert "Puerto Rico" in whole.name and "lower 48" in lower.name
    assert client.TWO_NATIONS in result.warnings
    assert len(asked) == 1


def test_a_level_or_worse_is_not_the_level_alone():
    worse = get("lower 48", start_date=date(2026, 12, 15), end_date=date(2026, 12, 15))
    alone = get(
        "lower 48",
        start_date=date(2026, 12, 15),
        end_date=date(2026, 12, 15),
        counting="only",
    )
    ((worse,), (alone,)) = (r.places[0].weeks for r in (worse, alone))
    assert worse.values["d1_or_worse"] == 32.67
    assert alone.values["d1_only"] == 17.92
    assert not set(worse.values) & set(alone.values) - {"none", "d4"}
    assert math.isclose(sum(alone.values.values()), 100, abs_tol=0.05)


def test_credit_is_in_the_authors_words():
    for result in (get("TX"), rank()):
        assert result.citation.startswith(constants.NOTICE)
        assert "NASA. Data courtesy of NDMC, via https://drought" in result.citation
        assert "2026-12-22, retrieved 2026-12-25" in result.citation
        for source in result.provenance:
            assert source.notice == constants.NOTICE
            assert constants.PERMISSION in source.licence


def test_a_range_leaves_out_the_map_of_the_week_before():
    # 2 December is a Wednesday: the map of the 1st was in force, but is older.
    result = get("CA", start_date=date(2026, 12, 2), end_date=date(2026, 12, 20))
    days = [w.map_date for w in result.places[0].weeks]
    assert days == ["2026-12-15", "2026-12-08"]
    # Between two maps you get the one in force.
    result = get("CA", start_date=date(2026, 12, 3), end_date=date(2026, 12, 4))
    assert [w.map_date for w in result.places[0].weeks] == ["2026-12-01"]


def test_worst_week_of_each_year():
    result = get("lower 48", start_date=date(2000, 1, 4), frequency="year")
    weeks = {w.map_date: w.values["d1_or_worse"] for w in result.places[0].weeks}
    assert weeks["2012-09-25"] == 65.45 and "2012-07-17" not in weeks
    assert weeks["2000-01-11"] == 24.93
    assert client.BY_YEAR in result.warnings
    # Three weeks of 2014 had all of California in drought. The worse levels decide.
    result = get("CA", start_date=date(2014, 1, 1), frequency="year")
    assert "2014-07-29" in [w.map_date for w in result.places[0].weeks]
    with pytest.raises(InvalidInput, match="or_worse"):
        get("CA", frequency="year", counting="only")


def test_people():
    result = get("US", "TX", measure="people")
    nation, texas = result.places
    assert nation.weeks[0].values["d1_or_worse"] == 72_483_227
    assert texas.weeks[0].values["d1_or_worse"] == 16_574_555
    assert client.PEOPLE in result.warnings and result.units == "People"
    share = get("US", measure="people_percent").places[0].weeks[0].values
    assert share["d1_or_worse"] == 23.24


def test_counties_by_name_and_code():
    result = get("Harris County, Texas", "35013", "Doña Ana County, New Mexico")
    harris, dona = result.places
    assert (harris.place_id, harris.name) == ("48201", "Harris County, TX")
    assert harris.weeks[0].values["d1_or_worse"] == 99.4
    assert (dona.place_id, dona.name) == ("35013", "Dona Ana County, NM")
    assert client.SMALL_AREAS in result.warnings
    assert get("travis, tx").places[0].place_id == "48453"


@pytest.mark.parametrize(
    "name, error, words",
    [
        ("Houston", NotFound, "no figures here for cities"),
        ("Harri County, Texas", NotFound, "no county"),
        ("Fairfax, Virginia", NotFound, "Fairfax County, VA; Fairfax City, VA"),
        ("Harris County, Guam", InvalidInput, "Guam"),
        ("48999", NotFound, "no figures"),
        ("", InvalidInput, "1 to 60"),
    ],
)
def test_places_it_does_not_have(name, error, words):
    with pytest.raises(error, match=words):
        get(name)


def test_nation_and_states_by_their_names():
    for name in ("US", "usa", "United States"):
        assert places.area(name) is places.NATION
    for name in ("lower 48", "CONUS", "Contiguous United States"):
        assert places.area(name) is places.CONTIGUOUS
    assert places.area("washington, d.c.").place_id == "DC"
    assert places.area("puerto rico").aoi == "72"


def test_dates():
    with pytest.raises(NotFound, match="2000-01-04"):
        get("TX", end_date=date(1999, 5, 1))
    with pytest.raises(InvalidInput, match="after"):
        get("TX", start_date=date(2020, 1, 1), end_date=date(2019, 1, 1))
    for call in (get, rank):
        name = "start_date" if call is get else "date"
        with pytest.raises(InvalidInput, match="not a forecast"):
            call(**{name: date(2027, 1, 5)})
    result = get("US", start_date=date(1990, 1, 1), end_date=date(2000, 1, 12))
    assert result.places[0].weeks[-1].map_date == "2000-01-04"
    assert "nothing is older" in result.warnings[0]


def test_too_many_rows_are_refused(monkeypatch):
    monkeypatch.setattr(constants, "MAX_ROWS", 5)
    with pytest.raises(InvalidInput, match="frequency 'year'"):
        get("US", "CONUS")


def test_a_gap_is_not_a_zero():
    line = usdm_files.HEADINGS["StateStatistics"] + "\n20261222,TX,{}"
    row = "39.25,60.75,,11.99,4.68,1.89,2026-12-22,2026-12-28,1"
    with pytest.raises(UpstreamError, match="layout"):
        client.parse(line.format(row).encode("utf-8"), "or_worse")
    row = row.replace(",,", ",37.25,")
    assert client.parse(line.format(row).encode("utf-8"), "or_worse")
    # The other way of counting must not pass for this one.
    with pytest.raises(UpstreamError, match="other way"):
        client.parse(line.format(row).encode("utf-8"), "only")


def test_rank_states():
    result = rank(limit=3)
    assert [r.place_id for r in result.rows] == ["AR", "LA", "MS"]
    assert result.ranked_by == "d1_or_worse" and result.map_date == "2026-12-22"
    assert (result.places_ranked, result.places_with_any) == (10, 7)
    # Mississippi has less drought than Louisiana, but more extreme drought.
    assert [r.place_id for r in rank(at_least="D3").rows[:3]] == ["AR", "MS", "LA"]


def test_ties_share_a_rank_and_are_counted():
    result = rank(order="lowest", limit=2)
    assert [(r.rank, r.name) for r in result.rows] == [
        (1, "District of Columbia"),
        (1, "New Jersey"),
    ]
    assert "1 more places have the same share" in result.warnings[0]


def test_rank_counties():
    texas = rank(level="county", state="Texas")
    assert [r.name for r in texas.rows][:2] == [
        "Harrison County, TX",
        "Harris County, TX",
    ]
    assert (texas.places_ranked, texas.places_covered) == (3, 1)
    assert rank(level="county").places_ranked == 9
    assert client.SMALL_AREAS in texas.warnings
    with pytest.raises(InvalidInput, match="level county"):
        rank(state="TX")
    with pytest.raises(InvalidInput, match="limit"):
        rank(limit=500)


def check(series_id, period, value, **more):
    figure = CitedFigure(
        source="usdm", series_id=series_id, period=period, value=value, **more
    )
    return asyncio.run(check_answer("How much is in drought?", [figure]))


def test_answers_are_checked():
    conus, only = "area_percent/D1/lower 48", "area_percent/D1-only/lower 48"
    assert check(conus, "2026-12-22", "32.4", unit="percent").confirmed == [0]
    assert check(only, "2026-12-15", "17.9", unit="percent").confirmed == [0]
    # The share of the whole country given as that of the lower 48.
    assert check(conus, "2026-12-22", "27.2").problems[0].check == "value"
    assert check("people/D1/US", "2026-12-22", "72.5", unit="million").confirmed == [0]
    change = check(conus, "2026-12-22", "-0.23", measure="change")
    assert change.confirmed == [0]
    # A map of last month is not the newest.
    old = check("area_percent/D1/US", "2026-11-03", "36.78")
    assert [p.check for p in old.problems] == ["newer_period"]
    assert "2026-12-22" in old.problems[0].problem


@pytest.mark.parametrize(
    "series_id, period",
    [
        ("area_percent/D5/Texas", "2026-12-22"),
        ("area/D1/Texas", "2026-12-22"),
        ("area_percent/D1/Houston", "2026-12-22"),
        ("area_percent/D1/Texas", "2026-12"),
    ],
)
def test_wrong_series_are_reported(series_id, period):
    result = check(series_id, period, "1")
    assert not result.confirmed and result.problems


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        ("Is there a drought in Texas?", "usdm_get_drought", {"places": ["Texas"]}),
        (
            "How much of the US is in drought?",
            "usdm_get_drought",
            {"places": ["US", "lower 48"]},
        ),
        (
            "Was Harris County, Texas in drought on November 3, 2026?",
            "usdm_get_drought",
            {
                "places": ["Harris County, Texas"],
                "start_date": "2026-11-03",
                "end_date": "2026-11-03",
            },
        ),
        (
            "What was the worst drought ever in California?",
            "usdm_get_drought",
            {"places": ["California"], "start_date": "2000-01-04", "frequency": "year"},
        ),
        (
            "How many people live in drought?",
            "usdm_get_drought",
            {"places": ["US", "lower 48"], "measure": "people"},
        ),
        ("Which states have the worst drought?", "usdm_rank_places", {}),
        (
            "Which Texas counties were in extreme drought in August 2022?",
            "usdm_rank_places",
            {
                "level": "county",
                "state": "Texas",
                "at_least": "D3",
                "date": "2022-08-31",
            },
        ),
        ("¿Qué estados tienen la peor sequía?", "usdm_rank_places", {}),
        ("¿Dónde hay sequía?", "usdm_rank_places", {}),
        (
            "Where in Texas is the drought worst?",
            "usdm_rank_places",
            {"level": "county", "state": "Texas"},
        ),
        (
            "¿Qué estados tienen sequía severa?",
            "usdm_rank_places",
            {"at_least": "D2"},
        ),
    ],
)
def test_plans(question, tool, arguments):
    plan = plan_query(question)
    assert not plan.not_covered
    (step,) = [s for t in plan.topics for s in t.steps if s.tool.startswith("usdm")]
    assert (step.tool, step.arguments) == (tool, arguments)


def test_drought_and_rain_are_apart():
    def used(question):
        return {s.tool for t in plan_query(question).topics for s in t.steps}

    assert used("How bad is the drought in Ohio?") == {"usdm_get_drought"}
    assert not any(t.startswith("usdm") for t in used("How much did it rain in Ohio?"))


CASES = [
    ("usdm_get_drought", {}),
    ("usdm_get_drought", {"places": ["TX", "US", "48201"]}),
    ("usdm_get_drought", {"places": ["US", "PR"], "measure": "people"}),
    (
        "usdm_get_drought",
        {"places": ["lower 48", "CA"], "start_date": "2000-01-04", "frequency": "year"},
    ),
    (
        "usdm_get_drought",
        {"places": ["US"], "counting": "only", "end_date": "2026-12-15"},
    ),
    ("usdm_rank_places", {}),
    ("usdm_rank_places", {"order": "lowest", "limit": 5}),
    ("usdm_rank_places", {"level": "county", "at_least": "D2"}),
    ("usdm_rank_places", {"level": "county", "state": "VA", "at_least": "D0"}),
]


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(usdm_files.answer(self.path).encode("utf-8"))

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
    path.write_text(
        code.replace(constants.API, server) + SAVE[language], encoding="utf-8"
    )
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    given = {
        k: date.fromisoformat(v) if k.endswith("date") else v
        for k, v in arguments.items()
    }
    result = asyncio.run(getattr(tools, tool)(**given))
    wanted = flat(result)
    assert len(rows) == len(wanted)
    for row, (place, day, values) in zip(rows, wanted, strict=True):
        assert (row["place"], row["map_date"]) == (place, day)
        assert {n: float(row[n]) for n in values} == pytest.approx(values)
    if tool == "usdm_rank_places":
        assert [int(r["rank"]) for r in rows] == [r.rank for r in result.rows]


def flat(result):
    if hasattr(result, "rows"):
        return [(r.place_id, result.map_date, r.values) for r in result.rows]
    # The scripts keep the service's own name for the whole country.
    names = {"US": "Total"}
    found = [
        (names.get(p.place_id, p.place_id), w.map_date, w.values)
        for p in result.places
        for w in p.weeks
    ]
    return sorted(found, key=lambda row: row[0])


def test_scripts_take_no_free_text():
    for place in ("Harris County, Texas", '"); import os #', "4820１"):
        with pytest.raises(InvalidInput, match="FIPS"):
            reproduce_code("usdm_get_drought", {"places": [place]})
