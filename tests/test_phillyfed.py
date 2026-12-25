"""The tool and its scripts on a piece of the real file: 2024 to 2026."""

import asyncio
import csv
import functools
import os
import shutil
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from benchmark.run import PAYROLL_REPLY, saved_replies
from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.archive.files import BY_ID
from unitedstats.census.questions import months
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.phillyfed import client, constants
from unitedstats.phillyfed.tools import phillyfed_get_payroll_revisions
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

TOOL = "phillyfed_get_payroll_revisions"


@pytest.fixture(autouse=True)
def saved_file():
    with saved_replies():
        yield


def revisions(*args, **kwargs):
    return asyncio.run(phillyfed_get_payroll_revisions(*args, **kwargs))


def changes(result, month):
    found = next(m for m in result.months if m.month == month)
    return [(v.release, v.release_number, v.change) for v in found.versions]


def test_a_month_as_first_published_and_as_revised():
    result = revisions(["2026-09"])
    assert changes(result, "2026-09") == [("2026-10", 1, 29), ("2026-11", 2, 60)]
    assert result.months[0].revision == 31
    assert result.months[0].versions[0].level == 159_044
    assert result.newest_release == "2026-11"
    assert any("BLS may have revised" in w for w in result.warnings)


def test_a_change_uses_both_months_of_the_same_report():
    # First levels of August and September 2026: 159,075 and 159,044, a fall of 31.
    assert changes(revisions(["2026-09"]), "2026-09")[0][2] == 29


def test_older_months_end_with_the_newest_report():
    found = changes(revisions(["2024-03"]), "2024-03")
    assert found[:3] == [("2024-04", 1, 303), ("2024-05", 2, 315), ("2024-06", 3, 310)]
    assert found[3][0] == "2026-11" and len(found) == 4


def test_every_version_leaves_out_the_reports_that_changed_nothing():
    found = changes(revisions(["2024-03"], every_version=True), "2024-03")
    assert [release for release, _, _ in found] == [
        "2024-04",
        "2024-05",
        "2024-06",
        "2025-02",
        "2026-02",
    ]


def test_one_report():
    result = revisions(as_of="2026-10")
    assert [m.month for m in result.months] == [f"2026-0{n}" for n in range(4, 10)]
    assert changes(result, "2026-09") == [("2026-10", 1, 29)]
    assert "as published in 2026-10" in result.citation


def test_a_month_without_a_report_is_not_a_release():
    # The government was shut down in October 2025.
    result = revisions(["2025-08"])
    assert [r for r, _, _ in changes(result, "2025-08")][:2] == ["2025-09", "2025-11"]
    stood = revisions(["2025-08"], as_of="2025-10")
    assert changes(stood, "2025-08") == [("2025-09", 1, 22)]
    assert "no jobs report in 2025-10" in stood.warnings[0]


def test_what_the_file_does_not_have():
    with pytest.raises(NotFound, match="ends with the report of 2026-11"):
        revisions(["2026-09"], as_of="2026-12")
    with pytest.raises(NotFound, match="starts in 2024-01"):
        revisions(["2026-09"], as_of="2020-01")
    with pytest.raises(NotFound, match="No figure for 2026-11"):
        revisions(["2026-11"])
    partly = revisions(["2026-10", "2026-11"])
    assert "No figure for 2026-11 in the file." in partly.warnings


@pytest.mark.parametrize(
    "arguments",
    [
        {"months": ["2026"]},
        {"months": ["2026-13"]},
        {"as_of": "2026-11-06"},
        {"as_of": "2026-11", "every_version": True},
        {"months": [f"20{y}-{m:02d}" for y in (24, 25, 26) for m in range(1, 13)]},
    ],
)
def test_bad_arguments(arguments):
    with pytest.raises(InvalidInput):
        revisions(**arguments)
    with pytest.raises(InvalidInput):
        reproduce_code(TOOL, arguments)


@pytest.mark.parametrize("content", [b"not a workbook", b""])
def test_an_unreadable_file(content):
    with pytest.raises(UpstreamError, match="unexpected layout"):
        client.parse(content)


# check_answer


def check(value, report="2026-11", question="How many jobs were added in September?"):
    figure = CitedFigure(
        value=value,
        period="2026-09",
        series_id=f"payrolls/{report}",
        source="phillyfed",
        unit="jobs",
        measure="change",
    )
    return asyncio.run(check_answer(question, [figure]))


FIRST = "How many jobs did BLS first report for September 2026?"


def test_a_past_figure_is_confirmed():
    result = check("60,000", question=FIRST)
    assert result.confirmed == [0] and not result.not_checked
    assert any("first published in 2026-10" in n.note for n in result.notes)
    first = check("29,000", "2026-10", FIRST)
    assert first.confirmed == [0]
    assert not any("first published" in n.note for n in first.notes)


def test_a_wrong_past_figure_is_reported():
    assert [p.check for p in check("29,000", question=FIRST).problems] == ["value"]
    assert [p.check for p in check("60,000", "2027-01").problems] == ["series"]


# plan_query


def planned(question):
    steps = [s for topic in plan_query(question).topics for s in topic.steps]
    return next((s.arguments for s in steps if s.tool == TOOL), None)


@pytest.mark.parametrize(
    "question, arguments",
    [
        ("What did BLS first report for jobs in August 2024?", {"months": ["2024-08"]}),
        (
            "What did the jobs report published in November 2026 say?",
            {"as_of": "2026-11"},
        ),
        ("How have the job numbers been revised?", {}),
        ("¿Cuánto se revisó el empleo de marzo de 2026?", {"months": ["2026-03"]}),
        ("How many jobs were added in October 2026?", None),
        ("How was GDP for 2025 revised?", None),
    ],
)
def test_plans(question, arguments):
    assert planned(question) == arguments


def test_a_year_is_its_twelve_months():
    asked = planned("How much were the 2024 job gains revised?")
    assert asked["months"][0] == "2024-01" and len(asked["months"]) == 12


def test_a_date_with_its_day_is_not_a_month_asked_about():
    question = "Jobs in September 2026, by the figure published on December 4, 2026?"
    assert months(question) == (["2026-09"], [])


def test_the_archive_says_where_older_payroll_figures_are():
    assert TOOL in BY_ID["bls-headline-series"].earlier


# Scripts


@pytest.fixture
def url():
    handler = functools.partial(
        SimpleHTTPRequestHandler, directory=str(PAYROLL_REPLY.parent)
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/{PAYROLL_REPLY.name}"
    server.shutdown()


SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"months": ["2023-12", "2024-03", "2025-09"]},
        {"months": ["2024-03"], "every_version": True},
        {"as_of": "2025-10"},
    ],
)
def test_scripts_give_what_the_tool_gives(language, arguments, url, tmp_path):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if runner is None:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(TOOL, arguments, language).scripts[0].code
    assert constants.FILE in code
    script = tmp_path / "script"
    script.write_text(code.replace(constants.FILE, url) + SAVE[language])
    done = subprocess.run(
        [runner, str(script)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv") as file:
        rows = list(csv.DictReader(file))
    assert rows == [
        {
            key: "NA" if value is None else str(value)
            for key, value in {"month": m.month, **v.model_dump()}.items()
        }
        for m in revisions(**arguments).months
        for v in m.versions
    ]
