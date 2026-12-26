"""Offline tests of enrollment in Medicare, Medicaid and CHIP, from CMS."""

import asyncio
import csv
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlencode

import pytest
from cms_files import ROWS, medicaid_csv, medicare_answer

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.cms import client, constants, medicaid, medicare
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

FILE = constants.MEDICAID_FILES + "data/pi-dataset-november-2026-release.csv"
RECORD = {"modified": "2026-11-30", "distribution": [{"downloadURL": FILE}]}


@pytest.fixture(autouse=True)
def served(monkeypatch):
    cache.clear()
    answers = {"record": RECORD, "file": medicaid_csv(), "asked": []}

    async def get_json(url, params):
        if url == constants.MEDICAID_RECORD:
            return answers["record"]
        answers["asked"].append(params)
        return answers.get("medicare", medicare_answer)(f"{url}?{urlencode(params)}")

    async def get_file(url):
        assert url == FILE
        return Download(answers["file"], datetime(2026, 12, 25, tzinfo=UTC))

    monkeypatch.setattr(client, "get_json", get_json)
    monkeypatch.setattr(client, "get_file", get_file)
    yield answers
    cache.clear()


def run(coroutine):
    return asyncio.run(coroutine)


def says(result, text):
    return any(text in warning for warning in result.warnings)


# Medicare


def test_medicare_gives_a_year_and_the_month_before_it(served):
    result = run(medicare.get_medicare())
    assert [r.period for r in result.rows][::12] == ["2026-08", "2025-08"]
    assert result.rows[0].model_dump() == {
        "place": "United States",
        "period": "2026-08",
        "beneficiaries": 70_900_943,
        "original_medicare": 34_690_423,
        "medicare_advantage": 36_210_520,
        "medicare_advantage_percent": 51.1,
        "aged": 64_176_646,
        "disabled": 6_724_297,
        "part_d": 57_513_937,
        "dual_eligible": 12_129_039,
    }
    assert "data through 2026-08" in result.citation
    assert says(result, "Never add Medicare to Medicaid")
    assert says(result, "abroad") and not says(result, "average over the year")
    assert len(served["asked"]) == 1
    assert run(medicare.get_medicare()).provenance[0].cached


def test_a_year_is_an_average_and_says_so():
    result = run(medicare.get_medicare(None, "year"))
    assert [r.period for r in result.rows] == ["2025", "2024", "2023", "2022", "2021"]
    assert result.rows[1].beneficiaries == 67_995_116
    assert says(result, "average over the year")


def test_states_and_the_nation_of_one_month():
    result = run(medicare.get_medicare(["TX", "US", "Guam"], start="2026-08"))
    assert [(r.place, r.beneficiaries) for r in result.rows] == [
        ("United States", 70_900_943),
        ("Texas", 5_044_340),
        ("Guam", 21_137),
    ]
    # Connecticut and the rest are not in the test rows, and are named.
    states = run(medicare.get_medicare(["all states"]))
    assert says(states, "CMS has no row for Alabama 2026-08")
    assert {r.period for r in states.rows} == {"2026-08"}


def test_hidden_counts_are_null_and_not_zero():
    result = run(medicare.get_medicare(["Loving County, Texas"], end="2026-08"))
    row = result.rows[0]
    assert (row.beneficiaries, row.disabled) == (16, 0)
    assert row.medicare_advantage is None and row.medicare_advantage_percent is None
    assert says(result, "from 1 to 10") and says(result, "not zero")


@pytest.mark.parametrize(
    "asked, place",
    [
        ("Harris County, TX", "Harris County, Texas"),
        ("harris, texas", "Harris County, Texas"),
        ("Dona Ana, New Mexico", "Doña Ana County, New Mexico"),
        ("Baltimore City, MD", "Baltimore City, Maryland"),
        ("Baltimore County, MD", "Baltimore County, Maryland"),
    ],
)
def test_counties_by_name(asked, place):
    result = run(medicare.get_medicare([asked], start="2026-08", end="2026-08"))
    assert [r.place for r in result.rows] == [place]
    # The scripts look for the same names, in small letters.
    county = place.split(", ")[0]
    if county.isascii():
        written = asked.split(",")[0].strip()
        assert county.lower() in [n.lower() for n in medicare.spellings(written)]


def test_a_county_that_is_not_there():
    with pytest.raises(NotFound, match="Baltimore City, Maryland; Baltimore County"):
        run(medicare.get_medicare(["Baltimore, Maryland"]))
    with pytest.raises(NotFound, match="Close names: Harris County"):
        run(medicare.get_medicare(["Harrison, Texas"]))


def test_connecticut_changed_its_counties():
    result = run(
        medicare.get_medicare(["Fairfield County, CT"], "year", "2020", "2023")
    )
    assert [r.period for r in result.rows] == ["2021", "2020"]
    assert says(result, "nine planning regions")
    assert says(result, "no row for Fairfield County, Connecticut 2023")


def test_ranking_counties():
    result = run(medicare.get_medicare(["all counties"], rank_by="beneficiaries"))
    assert result.rows[0].place == "Los Angeles County, California"
    assert "Unknown" not in {r.place.split(",")[0] for r in result.rows}
    share = run(
        medicare.get_medicare(
            ["all counties in Texas"],
            rank_by="medicare_advantage_percent",
            top=1,
            lowest=True,
        )
    )
    assert [r.place for r in share.rows] == ["Terrell County, Texas"]
    assert share.total_places == 3
    assert says(share, "hides some counts of 1 of the places")
    assert says(share, "few people")


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"places": ["Ontario"]}, "not a place in these data"),
        ({"places": ["all counties"]}, "Use rank_by"),
        ({"places": ["all counties in Ontario"]}, "Name one state"),
        ({"frequency": "year", "start": "2025-10"}, "not a year"),
        ({"start": "October 2025"}, "not a month"),
        ({"start": "2026-08", "end": "2026-07"}, "start is after end"),
        ({"places": ["all states"], "start": "2025-08"}, "the limit is 300"),
        ({"places": ["all states"], "start": "2026", "rank_by": "aged"}, "Give one"),
    ],
)
def test_bad_medicare_requests(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        run(medicare.get_medicare(**arguments))


def test_dates_without_medicare_figures():
    with pytest.raises(NotFound, match="2019 to 2025"):
        run(medicare.get_medicare(None, "year", "2026"))


@pytest.mark.parametrize(
    "answer, message",
    [
        ({"error": "x"}, "unexpected shape"),
        ([{"YEAR": "2026"}], "cannot read"),
        (ROWS[:1] * 5000, "cut its reply"),
    ],
)
def test_a_changed_medicare_answer_is_an_error(served, answer, message):
    served["medicare"] = lambda url: answer
    with pytest.raises(UpstreamError, match=message):
        run(medicare.get_medicare())


# Medicaid and CHIP


def test_medicaid_gives_the_newest_report_of_each_month():
    result = run(medicaid.get_medicaid(None, "2026-07"))
    newest, before = result.rows
    # As in CMS's own snapshot of August 2026.
    assert newest.model_dump() == {
        "place": "United States",
        "period": "2026-08",
        "report": "preliminary",
        "total": 72_825_749,
        "medicaid": 65_606_994,
        "chip": 7_218_755,
        "children": 34_818_439,
        "adults": 38_007_310,
        "preliminary_total": 72_825_749,
    }
    assert (before.report, before.total) == ("updated", 73_451_276)
    assert before.preliminary_total == 72_946_510
    assert result.data_as_of == "2026-11-30"
    assert "released 2026-11-30" in result.citation
    assert says(result, "2026-08 is preliminary") and says(result, "not comparable")
    assert says(result, "Never add Medicaid or CHIP to Medicare")


def test_preliminary_reports_only():
    result = run(medicaid.get_medicaid(["TX"], "2026-07", None, "preliminary"))
    assert {r.report for r in result.rows} == {"preliminary"}
    assert [r.total for r in result.rows] == [3_871_280, 3_891_857]


def test_a_missing_figure_is_not_zero():
    result = run(medicaid.get_medicaid(["AZ"], "2024-01", "2024-01"))
    assert result.rows[0].total == 2_031_553 and result.rows[0].children is None
    assert says(result, "Unable to provide data") and says(result, "Arizona 2024-01")
    empty = run(medicaid.get_medicaid(["RI"], "2024-12", "2024-12"))
    assert empty.rows[0].total is None


def test_the_nation_names_the_states_it_lacks():
    result = run(medicaid.get_medicaid(None, "2024-12", "2024-12"))
    # Only Rhode Island is in the test rows of that month, with nothing.
    assert result.rows[0].total is None
    result = run(medicaid.get_medicaid(None, "2025-02", "2025-02"))
    assert says(result, "total figure leaves out Alabama")


def test_states_that_changed_what_they_count():
    result = run(medicaid.get_medicaid(["CA"], "2026-02", "2026-03"))
    assert says(result, "From March 2026 California")
    after = run(medicaid.get_medicaid(["CA"], "2026-07", "2026-08"))
    assert not says(after, "From March 2026")
    assert says(run(medicaid.get_medicaid(["MT"], "2026-07")), "Montana corrected")
    assert not says(run(medicaid.get_medicaid(["TX"], "2026-07")), "Montana")


def test_the_figure_before_the_expansion():
    result = run(medicaid.get_medicaid(["TX", "CT"], "2013-09", "2013-09"))
    assert [(r.place, r.total) for r in result.rows] == [
        ("Texas", 4_203_449),
        ("Connecticut", None),
    ]
    assert says(result, "average of July to September 2013")


def test_all_states_leaves_out_the_territories():
    result = run(medicaid.get_medicaid(["all states"]))
    assert len(result.rows) == 51 and result.rows[0].place == "California"


@pytest.mark.parametrize(
    "arguments, message",
    [
        ((["Puerto Rico"],), "no figures for Puerto Rico"),
        ((["Harris County, Texas"],), "not by county"),
        ((None, "2026-13"), "not a month"),
        ((["all states"], "2013-09"), "the limit is 300"),
    ],
)
def test_bad_medicaid_requests(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        run(medicaid.get_medicaid(*arguments))


def test_months_without_medicaid_figures():
    with pytest.raises(NotFound, match="to 2026-08"):
        run(medicaid.get_medicaid(None, "2015-01", "2015-12"))


@pytest.mark.parametrize(
    "record, message",
    [
        ({}, "no longer names the file"),
        ({"distribution": [{"downloadURL": "https://x.test/a.csv"}]}, "unknown addr"),
    ],
)
def test_a_changed_record_is_an_error(served, record, message):
    served["record"] = record
    with pytest.raises(UpstreamError, match=message):
        run(medicaid.get_medicaid())


def test_a_changed_file_is_an_error(served):
    served["file"] = served["file"].replace(b"Total CHIP", b"All CHIP")
    with pytest.raises(UpstreamError, match="another layout"):
        run(medicaid.get_medicaid())


# check_answer


def test_check_answer():
    figures = [
        ("medicare/beneficiaries/US", "2026-08", "70.9", "million people", None),
        ("medicare/beneficiaries/US", "2025", "69.5", "million people", None),
        ("medicare/medicare_advantage_percent/US", "2026-08", "51", "percent", None),
        ("medicare/dual_eligible/Texas", "2026-08", "671,909", "people", None),
        ("medicare/aged/Harris County, TX", "2026-08", "610,744", "people", None),
        # The people in Medicare Advantage are not all of them.
        ("medicare/beneficiaries/US", "2026-08", "36.2", "million people", "value"),
        ("medicaid-preliminary/total/US", "2026-08", "72.8", "million people", None),
        ("medicaid-updated/total/US", "2026-07", "73.5", "million people", None),
        ("medicaid-updated/total/US", "2026-07", "72.9", "million people", "value"),
        ("medicaid-updated/children/TX", "2026-07", "2,967,564", "people", None),
    ]
    result = run(
        check_answer(
            "Medicare and Medicaid in July and August 2026, and in 2025?",
            [
                CitedFigure(source="cms", series_id=s, period=p, value=v, unit=u)
                for s, p, v, u, _ in figures
            ],
        )
    )
    wrong = {p.figure: p.check for p in result.problems}
    assert wrong == {i: f[4] for i, f in enumerate(figures) if f[4]}
    assert result.confirmed == [i for i, f in enumerate(figures) if not f[4]]
    assert any("2026-08 is preliminary" in note.note for note in result.notes)


@pytest.mark.parametrize(
    "series_id, text",
    [
        ("medicaid/total/US", "medicaid-preliminary or medicaid-updated"),
        ("medicaid-updated/total/US", "Cite 'medicaid-preliminary/total/United State"),
        ("medicaid-updated/spending/US", "Medicaid measure"),
        ("medicare/total/US", "Medicare measure"),
        ("part-b/total/US", "Write it as"),
    ],
)
def test_check_answer_explains_a_wrong_id(series_id, text):
    figure = CitedFigure(
        source="cms", series_id=series_id, period="2026-08", value=72_825_749
    )
    result = run(check_answer("How many in August 2026?", [figure]))
    assert result.confirmed == [] and text in result.model_dump_json()


# The planner


def steps(question):
    return {s.tool: s.arguments for t in plan_query(question).topics for s in t.steps}


@pytest.mark.parametrize(
    "question, expected",
    [
        ("How many people are on Medicare?", {"cms_get_medicare_enrollment": {}}),
        (
            "Medicare enrollment in Harris County, Texas in 2020",
            {
                "cms_get_medicare_enrollment": {
                    "places": ["Harris County, Texas"],
                    "frequency": "year",
                    "start": "2020",
                    "end": "2020",
                }
            },
        ),
        (
            "Which counties have the highest share of Medicare Advantage?",
            {
                "cms_get_medicare_enrollment": {
                    "places": ["all counties"],
                    "rank_by": "medicare_advantage_percent",
                }
            },
        ),
        ("How many dual eligibles are there?", {"cms_get_medicare_enrollment": {}}),
        (
            "How many people had Medicare in August 2026?",
            {"cms_get_medicare_enrollment": {"start": "2026-08", "end": "2026-08"}},
        ),
        (
            "Which states have the most people on Medicaid?",
            {"cms_get_medicaid_enrollment": {"places": ["all states"]}},
        ),
        (
            "How many people are on Medi-Cal?",
            {"cms_get_medicaid_enrollment": {"places": ["California"]}},
        ),
        ("How many children are on CHIP?", {"cms_get_medicaid_enrollment": {}}),
        (
            # The newest month is preliminary, so all of them must be.
            "How many people lost Medicaid since 2023?",
            {
                "cms_get_medicaid_enrollment": {
                    "start": "2023-01",
                    "report": "preliminary",
                }
            },
        ),
        (
            "What percent of Texans are on Medicaid?",
            {
                "cms_get_medicaid_enrollment": {"places": ["Texas"]},
                "calc_per_person": {
                    "source": "cms",
                    "series_id": "medicaid-updated/total/Texas",
                },
            },
        ),
        (
            "How many people have Medicare and Medicaid?",
            {"cms_get_medicare_enrollment": {}, "cms_get_medicaid_enrollment": {}},
        ),
    ],
)
def test_plans(question, expected):
    assert steps(question) == expected
    # Schools are not what "enrollment" asks about here.
    assert not plan_query(question).not_covered


@pytest.mark.parametrize(
    "question",
    [
        "What percent of Americans are covered by Medicaid?",
        "How many people have Medicaid coverage?",
        "How many people have health insurance through Medicare or Medicaid?",
        "Do more people have private insurance or Medicaid?",
        "How many people are uninsured?",
        "How much does the government spend on Medicare?",
        "How big is the Medicaid budget?",
        "What is Medicare tax revenue?",
        "How many potato chips does the US export?",
        "Semiconductor chip production",
        "Dual enrollment in high school",
    ],
)
def test_questions_that_other_agencies_answer(question):
    assert not any(tool.startswith("cms_") for tool in steps(question))


def test_the_survey_keeps_its_questions():
    for question in (
        "How many people have Medicaid coverage?",
        "How many people are uninsured?",
        "What percent of Americans are covered by Medicare?",
    ):
        assert set(steps(question)) == {"census_get_report_table"}


# The scripts


@pytest.fixture
def fake_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/medicare"):
                body = json.dumps(medicare_answer(self.path)).encode()
            elif self.path == "/record":
                url = f"http://127.0.0.1:{self.server.server_port}/file.csv"
                body = json.dumps({"distribution": [{"downloadURL": url}]}).encode()
            else:
                body = medicaid_csv()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


MEDICARE = "cms_get_medicare_enrollment"
MEDICAID = "cms_get_medicaid_enrollment"


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments, columns, expected",
    [
        (
            MEDICARE,
            {
                "places": ["US", "Harris, TX", "Loving, TX"],
                "start": "2026-08",
                "end": "2026-08",
            },
            ("place", "beneficiaries", "medicare_advantage_percent"),
            [
                ("United States", 70_900_943, 51.1),
                ("Harris County, Texas", 666_919, 60.8),
                ("Loving County, Texas", 16, None),
            ],
        ),
        (
            MEDICARE,
            {
                "places": ["all counties in Connecticut"],
                "frequency": "year",
                "start": "2021",
                "end": "2022",
            },
            ("place", "period", "medicare_advantage"),
            [
                ("Capitol Planning Region, Connecticut", 2022, 109_243),
                ("Fairfield, Connecticut", 2021, 61_936),
            ],
        ),
        (
            MEDICARE,
            {
                "places": ["all counties"],
                "rank_by": "aged",
                "top": 2,
                "start": "2026-08",
                "end": "2026-08",
            },
            ("place", "aged"),
            [
                ("Los Angeles County, California", 1_615_287),
                ("Harris County, Texas", 610_744),
            ],
        ),
        (
            MEDICAID,
            {"places": ["US", "TX"], "start": "2026-07", "end": "2026-08"},
            ("place", "period", "report", "total", "preliminary_total"),
            [
                ("United States", "2026-08", "preliminary", 72_825_749, 72_825_749),
                ("Texas", "2026-08", "preliminary", 3_871_280, 3_871_280),
                ("United States", "2026-07", "updated", 73_451_276, 72_946_510),
                ("Texas", "2026-07", "updated", 3_937_518, 3_891_857),
            ],
        ),
        (
            MEDICAID,
            {
                "places": ["AZ"],
                "start": "2024",
                "end": "2024",
                "report": "preliminary",
            },
            ("place", "total", "children"),
            [("Arizona", 2_031_553, None)],
        ),
    ],
)
def test_script_runs(
    fake_server, tmp_path, language, tool, arguments, columns, expected
):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if not runner:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    code = code.replace(constants.MEDICARE_API, f"{fake_server}/medicare")
    code = code.replace(constants.MEDICAID_RECORD, f"{fake_server}/record")
    save = {
        "python": '\ndata.write_csv("out.csv")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE, na = "")\n',
    }
    path = tmp_path / "script"
    path.write_text(code + save[language], encoding="utf-8")
    done = subprocess.run(
        [runner, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        | {"PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr

    def plain(text):
        try:
            return float(text) if text else None
        except ValueError:
            return text

    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        rows = [tuple(plain(row[c]) for c in columns) for row in csv.DictReader(file)]
    assert rows == expected


@pytest.mark.parametrize(
    "tool, arguments, message",
    [
        (MEDICARE, {"places": ['x"\nimport os']}, "not a place"),
        (MEDICARE, {}, "Give `start` and `end`"),
        (MEDICAID, {"start": "2026-07"}, "Give `start` and `end`"),
        (
            MEDICARE,
            {
                "places": ["Harris, TX", "all counties in Ohio"],
                "start": "2026-07",
                "end": "2026-07",
            },
            "in another",
        ),
    ],
)
def test_scripts_refuse(tool, arguments, message):
    with pytest.raises(InvalidInput, match=message):
        reproduce_code(tool, arguments)
