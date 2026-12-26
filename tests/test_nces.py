"""Offline tests, against a stand-in for the NAEP Data Service (nces_api.py)."""

import asyncio
import csv
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

import pytest
from nces_api import answer

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.calc.adjust import calc_per_person
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.nces import client, tools
from unitedstats.nces.constants import SERVICE
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

READING = {"subject": "reading", "grade": 4}
SAVE = {
    "python": '\n{name}.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv({name}, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    cache.clear()
    made = []

    async def get(url, params):
        assert url == SERVICE
        made.append(params)
        return answer(params)

    monkeypatch.setattr(client, "get_json", get)
    return made


def scores(**arguments):
    return asyncio.run(tools.nces_get_test_scores(**(READING | arguments)))


def states(**arguments):
    return asyncio.run(tools.nces_compare_states(**(READING | arguments)))


def test_scores_as_nces_prints_them():
    result = scores(places=["KY", "US"], start_year=1998)
    # nces.ed.gov, 2024220KY4.pdf: 218 in 2024, 217 in 2022 and 218 in 1998.
    found = {(r.place, r.year, r.accommodations): r for r in result.rows}
    printed = [found["Kentucky", y, True].published_as for y in (2024, 2022, 1998)]
    assert printed == [218, 217, 218]
    newest = result.rows[0]
    assert (newest.value, newest.standard_error) == (218.03, 1.61)
    assert result.units == "Average score on a scale from 0 to 500"
    assert "2024 Reading Assessment" in result.citation
    assert "public schools" in " ".join(result.warnings)


def test_a_change_is_real_only_if_nces_finds_it():
    result = scores(places=["Kentucky", "national"])
    kentucky, nation = result.changes
    assert (kentucky.from_year, kentucky.to_year) == (2022, 2024)
    assert (kentucky.change, kentucky.verdict) == (1.43, "not significantly different")
    assert (nation.change, nation.verdict) == (-2.45, "lower")


def test_a_year_with_two_versions_is_compared_on_the_one_with_accommodations():
    result = scores(places=["United States"], compare_year=1998)
    # Against the version without accommodations, the same change is significant.
    assert result.changes[0].change == 0.28
    assert result.changes[0].verdict == "not significantly different"
    both = [r.accommodations for r in result.rows if r.year == 1998]
    assert both == [True, False]
    assert "do not mix them" in " ".join(result.warnings)


def test_a_place_that_did_not_take_part_has_no_figure():
    result = scores(places=["AK"])
    assert result.no_data == ["Alaska: 1992, 1998"]
    assert min(r.year for r in result.rows) == 2003
    assert scores(places=["AK"], compare_year=1998).changes == []
    with pytest.raises(NotFound, match="not every place took part"):
        scores(places=["AK"], end_year=1998)


def test_figures_that_are_not_published_are_not_zero():
    result = scores(
        subject="mathematics",
        grade=8,
        places=["Puerto Rico"],
        measure="at_or_above_proficient",
    )
    rows = {r.year: r for r in result.rows}
    assert rows[2024].value is None and "rounds to zero" in rows[2024].note
    assert rows[2005].value is None and "reporting standards" in rows[2005].note
    assert (rows[2019].value, rows[2019].published_as) == (0.54, 1)
    assert result.no_data == ["Puerto Rico: 2007"]
    assert "not being at grade level" in " ".join(result.warnings)


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"places": ["Houston"]}, "School districts are not covered"),
        ({"places": ["TX", "CA", "NY", "FL", "OH", "KY"]}, "up to 5 places"),
        ({"grade": 12, "places": ["TX"]}, "nation only"),
        ({"compare_year": 2023}, "no such test in 2023"),
        ({"compare_year": 2024}, "has to be before 2024"),
        ({"end_year": 1980}, "no such test by 1980"),
        ({"start_year": 2022, "end_year": 2019}, "is after"),
    ],
)
def test_wrong_requests_are_explained(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        scores(**arguments)


def test_the_nation_is_compared_as_nces_does():
    result = states()
    rows = {r.place: r for r in result.rows}
    assert [r.place for r in result.rows][:2] == ["DoDEA schools", "Kentucky"]
    # NCES's Kentucky report says it is above the nation. The stricter test, for all
    # pairs of states at once, does not find it.
    assert (rows["Kentucky"].difference, rows["Kentucky"].verdict) == (3.76, "higher")
    assert (result.higher, result.lower, result.not_different) == (2, 1, 0)
    assert rows["National public"].verdict is None
    assert result.compared_with == "National public"


def test_a_state_is_compared_with_the_others(calls):
    result = states(compare_with="Kentucky", change_since=2019)
    rows = {r.place: r for r in result.rows}
    assert rows["DoDEA schools"].verdict == "higher"
    assert rows["Alaska"].difference == -16.44
    assert rows["National public"].change_verdict == "lower"
    assert rows["Alaska"].change_verdict == "not significantly different"
    # The nation would count as one more pair.
    pairs = next(c for c in calls if c["type"] == "sigacrossjuris")
    assert "NP" not in pairs["jurisdiction"].split(",")


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"grade": 12}, "grades 4 and 8"),
        ({"year": 2023}, "no such test in 2023"),
        ({"compare_with": "Puerto Rico"}, "Compare with a state"),
        ({"change_since": 2024}, "has to be before"),
    ],
)
def test_wrong_comparisons_are_explained(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        states(**arguments)


def test_a_newer_test_is_found(monkeypatch, calls):
    async def get(url, params):
        calls.append(params)
        reply = answer(params)
        for row in reply["result"]:
            row["year"] = 2026
        return reply

    monkeypatch.setattr(client, "get_json", get)
    samples = asyncio.run(client.samples_of("reading", 4))
    assert samples[-2:] == ("2024R3", "2026R3")


@pytest.mark.parametrize(
    "reply",
    [{"statusCode": 400, "result": "An error."}, {"status": 200, "result": [{}]}],
)
def test_an_unexpected_answer_is_an_error(monkeypatch, reply):
    async def get(url, params):
        return reply

    monkeypatch.setattr(client, "get_json", get)
    with pytest.raises(UpstreamError):
        scores()


def test_answers_are_kept_for_a_while(calls):
    first = scores()
    asked = len(calls)
    second = scores()
    assert len(calls) == asked
    assert (first.provenance.cached, second.provenance.cached) == (False, True)


def cite(series_id, value, unit, period="2024", **more):
    return CitedFigure(
        source="nces",
        series_id=series_id,
        value=value,
        unit=unit,
        period=period,
        **more,
    )


def check(*figures):
    return asyncio.run(check_answer("How are students doing?", list(figures)))


def test_check_answer_reads_scores_and_changes():
    result = check(
        cite("scores/reading/4/average_score/Kentucky", "218", "points"),
        cite("scores/reading/4/average_score/Kentucky", "225", "points"),
        cite("change/reading/4/average_score/2019/US", "-5", "points"),
        cite("change/reading/4/average_score/2022/KY", "1", "points"),
    )
    assert result.confirmed == [0, 2, 3]
    assert [(p.figure, p.check) for p in result.problems] == [(1, "value")]
    said = result.model_dump_json()
    assert "2024 is significantly lower than 2019" in said
    assert "2024 is not significantly different from 2022" in said


def test_check_answer_points_changes_to_their_series():
    figure = cite("scores/reading/4/average_score/US", "-2", "points", measure="change")
    assert "change/reading/4/average_score/YEAR" in check(figure).model_dump_json()


@pytest.mark.parametrize(
    "series_id",
    [
        "scores/reading/4/average_score",
        "scores/science/4/average_score/Texas",
        "points/reading/4/average_score/Texas",
        "change/reading/4/average_score/Texas",
        "change/reading/4/average_score/then/Texas",
    ],
)
def test_check_answer_explains_a_wrong_id(series_id):
    result = check(cite(series_id, "218", "points"))
    assert not result.confirmed


def test_scores_are_not_divided_by_people():
    with pytest.raises(InvalidInput, match="not a total"):
        asyncio.run(calc_per_person("nces", "scores/reading/4/average_score/Kentucky"))


def steps(question):
    return [
        (step.tool, step.arguments)
        for topic in plan_query(question).topics
        for step in topic.steps
    ]


@pytest.mark.parametrize(
    "question, tool, expected",
    [
        (
            "How have eighth grade math scores changed since 2019?",
            "nces_get_test_scores",
            {
                "subject": "mathematics",
                "grade": 8,
                "start_year": 2019,
                "compare_year": 2019,
            },
        ),
        (
            "What share of fourth graders were proficient in reading in Ohio in 2023?",
            "nces_get_test_scores",
            {
                "subject": "reading",
                "grade": 4,
                "measure": "at_or_above_proficient",
                "places": ["Ohio"],
                "start_year": 2022,
                "end_year": 2022,
            },
        ),
        (
            "Did 8th grade reading scores fall during the pandemic?",
            "nces_get_test_scores",
            {
                "subject": "reading",
                "grade": 8,
                "start_year": 2019,
                "compare_year": 2019,
            },
        ),
        (
            "Which states' 4th grade math scores fell since 2019?",
            "nces_compare_states",
            {"subject": "mathematics", "grade": 4, "change_since": 2019},
        ),
        (
            "Is California above Texas in 8th grade math in 2022?",
            "nces_compare_states",
            {
                "subject": "mathematics",
                "grade": 8,
                "year": 2022,
                "compare_with": "California",
            },
        ),
        (
            "How many 12th grade students are below basic in reading?",
            "nces_get_test_scores",
            {"subject": "reading", "grade": 12, "measure": "below_basic"},
        ),
        (
            "What were 4th grade reading scores in 2030?",
            "nces_get_test_scores",
            {"subject": "reading", "grade": 4},
        ),
    ],
)
def test_plans(question, tool, expected):
    assert steps(question) == [(tool, expected)]


def test_a_question_without_a_grade_gets_both():
    grades = {(a["subject"], a["grade"]) for _, a in steps("Are test scores falling?")}
    assert grades == {(s, g) for s in ("reading", "mathematics") for g in (4, 8)}


@pytest.mark.parametrize(
    "question",
    [
        "How many students are enrolled in public schools?",
        "What is the average SAT score?",
        "How many American students are there?",
    ],
)
def test_what_is_not_covered_is_said(question):
    plan = plan_query(question)
    assert not plan.topics
    assert "graduation rates" in plan.not_covered[0].label


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            reply = answer(dict(parse_qsl(urlsplit(self.path).query)))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}/"
    http.shutdown()


def script_rows(result, url, folder, name="data"):
    language = result.scripts[0].language
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = result.scripts[0].code.replace(SERVICE, url)
    path = folder / "script"
    path.write_text(code + SAVE[language].format(name=name), encoding="utf-8")
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=folder,
        env={
            **os.environ,
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert list((folder / "data/raw" / result.tool).iterdir())
    with open(folder / "out.csv", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def near(value):
    return pytest.approx(value, abs=0.00501)


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"places": ["KY", "AK", "US"], "compare_year": 1998, "start_year": 1998},
        {"places": ["KY"], "start_year": 2019, "end_year": 2022},
    ],
)
def test_score_scripts_match_the_tool(arguments, language, server, tmp_path):
    result = scores(**arguments)
    code = reproduce_code("nces_get_test_scores", READING | arguments, language)
    rows = script_rows(code, server, tmp_path)
    theirs = {(r["year"], r["accommodations"].lower(), r["value"][:6]) for r in rows}
    ours = {
        (str(r.year), str(r.accommodations).lower(), f"{r.value:.2f}")
        for r in result.rows
    }
    assert len(rows) == len(result.rows) == len(theirs) == len(ours) > 0
    values = sorted(float(r["value"]) for r in rows)
    assert values == [near(v) for v in sorted(r.value for r in result.rows)]
    errors = sorted(float(r["standard_error"]) for r in rows)
    assert errors == [near(e) for e in sorted(r.standard_error for r in result.rows)]


@pytest.mark.parametrize("language", ["python", "r"])
def test_the_change_in_a_script_matches_the_tool(language, server, tmp_path):
    arguments = {"places": ["KY", "US"], "compare_year": 1998}
    changes = scores(**arguments).changes
    code = reproduce_code("nces_get_test_scores", READING | arguments, language)
    rows = script_rows(code, server, tmp_path, "changes")
    assert sorted(float(r["change"]) for r in rows) == [
        near(c) for c in sorted(c.change for c in changes)
    ]
    assert {r["significant"].lower() for r in rows} == {"false"}


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments", [{}, {"compare_with": "KY", "change_since": 2019}, {"year": 2024}]
)
def test_state_scripts_match_the_tool(arguments, language, server, tmp_path):
    words = {
        "HIGHER": "higher",
        "LOWER": "lower",
        "EQUAL": "not significantly different",
        "NA": None,
    }
    result = states(**arguments)
    code = reproduce_code("nces_compare_states", READING | arguments, language)
    rows = script_rows(code, server, tmp_path)
    assert len(rows) == len(result.rows) > 3
    for row, ours in zip(rows, result.rows, strict=True):
        assert float(row["value"]) == near(ours.value)
        assert words[row["verdict"]] == ours.verdict
        if ours.difference is not None:
            assert float(row["difference"]) == near(ours.difference)
        if "change_since" in arguments:
            assert float(row["change"]) == near(ours.change)
            assert words[row["change_verdict"]] == ours.change_verdict


def test_scripts_check_their_arguments():
    for tool, arguments in (
        ("nces_get_test_scores", {"places": ["Houston"]}),
        ("nces_get_test_scores", {"compare_year": 2023}),
        ("nces_compare_states", {"grade": 12}),
        ("nces_compare_states", {"year": 2023}),
        ("nces_compare_states", {"change_since": 2023}),
    ):
        with pytest.raises(InvalidInput):
            reproduce_code(tool, READING | arguments)
