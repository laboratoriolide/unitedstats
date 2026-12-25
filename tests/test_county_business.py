"""County Business Patterns, run on small copies of the files with a few real figures."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from zipfile import ZipFile

import pytest

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.census import constants, county_business
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
HEADING = (
    '"fipstate","fipscty","naics","emp_nf","emp","qp1_nf","qp1","ap_nf","ap","est"\n'
)
# Autauga and San Mateo were read in the published file on 2026-12-25. The rest is made up.
ROWS = """\
"01","001","------","G",12749,"G",125014,"G",527009,968
"01","001","11----","H",50,"G",667,"G",2945,10
"01","001","31----","G",2000,"G",30000,"G",120000,30
"01","001","311///","G",100,"G",1000,"G",4000,3
"01","003","------","H",72022,"G",775329,"G",3000000,6409
"01","003","31----","S",0,"S",0,"S",0,40
"01","999","------","G",90000,"G",9000000,"G",90000000,50
"06","081","------","G",477938,"G",22999332,"H",87650568,21569
"06","003","------","J",300,"J",20000,"J",90000,40
"35","013","------","G",50000,"G",400000,"G",1750000,3800
"""
NAMES = (
    '"fipstate","fipscty","county_name"\n'
    '"01","001","Autauga County, Alabama"\n"01","003","Baldwin County, Alabama"\n'
    '"06","081","San Mateo County, California"\n"06","003","Alpine County, California"\n'
    '"35","013","Doña Ana County, New Mexico"\n'
)


def zipped(text, year=2023):
    file = BytesIO()
    with ZipFile(file, "w") as folder:
        folder.writestr(f"cbp{year % 100}co.txt", text)
    return file.getvalue()


SERVED = {
    "/2023/cbp23co.zip": zipped(HEADING + ROWS),
    "/2022/cbp22co.zip": zipped(HEADING + ROWS, 2022),
    "/names/georef22.txt": NAMES.encode("latin-1"),
    "/names/georef17.txt": NAMES.encode("latin-1"),
}


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = SERVED.get(self.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(autouse=True)
def census(server, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(constants, "COUNTY_BUSINESS_FILES", server)
    monkeypatch.setattr(constants, "COUNTY_BUSINESS_NAMES", f"{server}/names")

    class Today(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 25, tzinfo=UTC)

    monkeypatch.setattr(county_business, "datetime", Today)
    cache.clear()


def get(*places, **options):
    if places:
        options["geographies"] = list(places)
    return asyncio.run(county_business.get_county_business(**options))


def names(result):
    return [p.geography for p in result.places]


def test_a_county():
    result = get("Autauga County, Alabama")
    [place] = result.places
    assert (place.jobs, place.annual_payroll, place.establishments) == (
        12749,
        527009,
        968,
    )
    assert place.pay_per_job == round(527009000 / 12749)
    assert result.year == 2023 and "cbp23co.zip" in result.citation
    text = " ".join(result.warnings)
    assert "most government employees" in text and "not a wage" in text


def test_a_ranking_by_pay_leaves_out_small_counties_and_says_so():
    result = get(rank_by="pay_per_job")
    assert names(result)[0] == "San Mateo County, California"
    assert result.places[0].pay_per_job == 183393
    assert "Alpine County, California" not in names(result)
    assert "Left out: 1 smaller" in " ".join(result.warnings)
    everyone = get(rank_by="pay_per_job", min_jobs=0)
    assert names(everyone)[0] == "Alpine County, California"


def test_the_lowest_and_one_state():
    lowest = get(rank_by="establishments", lowest=True, top=1)
    assert names(lowest) == ["Alpine County, California"]
    assert len(get("all counties in Alabama").places) == 2


def test_withheld_and_unlisted_figures_are_empty():
    result = get("all counties in Alabama", industry="manufacturing")
    withheld = result.places[1]
    assert (withheld.jobs, withheld.pay_per_job, withheld.establishments) == (
        None,
        None,
        40,
    )
    unlisted = get("San Mateo County, California", industry="manufacturing")
    assert unlisted.places[0].establishments is None
    assert "fewer than three" in " ".join(unlisted.warnings)


@pytest.mark.parametrize(
    "places, options, error, words",
    [
        (["Texas"], {}, InvalidInput, "counties only"),
        (["Autauga, Alabama"], {}, NotFound, "Autauga County, Alabama"),
        ([], {"year": 2017}, InvalidInput, "from 2018 on"),
        ([], {"year": 2024}, NotFound, "latest year is 2023"),
        ([], {"top": 3}, InvalidInput, "rank_by"),
        ([], {"min_jobs": 3}, InvalidInput, "needs rank_by"),
    ],
)
def test_refusals(places, options, error, words):
    with pytest.raises(error, match=words):
        get(*places, **options)


def test_a_file_without_its_columns_is_refused(monkeypatch):
    moved = zipped(HEADING.replace("emp_nf", "flag") + ROWS)
    monkeypatch.setitem(SERVED, "/2023/cbp23co.zip", moved)
    with pytest.raises(UpstreamError):
        get()


def check(value, unit, measure):
    given = CitedFigure(
        source="census",
        value=value,
        period="2023",
        unit=unit,
        series_id=f"cbp/all/{measure}/San Mateo County, California",
    )
    return asyncio.run(check_answer("Which county pays the most?", [given]))


def test_check_answer():
    assert not check("183,393", "dollars", "pay_per_job").problems
    assert check("190,000", "dollars", "pay_per_job").problems[0].check == "value"


@pytest.mark.parametrize(
    "question, arguments",
    [
        (
            "Which county has the highest wages?",
            {"geographies": ["all counties"], "rank_by": "pay_per_job"},
        ),
        (
            "Which counties in Texas had the fewest factory jobs in 2021?",
            {
                "geographies": ["all counties in Texas"],
                "industry": "manufacturing",
                "rank_by": "jobs",
                "lowest": True,
                "year": 2021,
            },
        ),
        (
            "¿Qué condado tiene los salarios más altos?",
            {"geographies": ["all counties"], "rank_by": "pay_per_job"},
        ),
    ],
)
def test_plans(question, arguments):
    [topic] = plan_query(question).topics
    [step] = topic.steps
    assert (step.tool, step.arguments) == ("census_get_county_business", arguments)


def test_growth_is_not_ranked():
    guidance = " ".join(plan_query("Which county is adding the most jobs?").guidance)
    assert "not growth" in guidance


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {"rank_by": "pay_per_job", "top": 3},
        {
            "geographies": ["Doña Ana County, New Mexico", "all counties in Alabama"],
            "industry": "all",
        },
        {"industry": "manufacturing", "geographies": ["all counties in Alabama"]},
    ],
)
def test_scripts_match_the_tool(language, arguments, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    arguments = {**arguments, "year": 2023}
    path = tmp_path / "script"
    made = reproduce_code("census_get_county_business", arguments, language)
    path.write_text(made.scripts[0].code + SAVE[language], encoding="utf-8")
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    assert done.returncode == 0, done.stderr

    def number(text):
        return None if text == "NA" else float(text)

    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        found = [
            (r["geography"], number(r["jobs"]), number(r["pay_per_job"]))
            for r in csv.DictReader(file)
        ]
    places = get(**arguments).places
    expected = [(p.geography, p.jobs, p.pay_per_job) for p in places]
    if "rank_by" not in arguments:
        found, expected = sorted(found, key=str), sorted(expected, key=str)
    assert found == expected
