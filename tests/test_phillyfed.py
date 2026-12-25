"""The tools and their scripts on a piece of the real files: 2024 to 2026."""

import asyncio
import csv
import functools
import itertools
import os
import shutil
import subprocess
import sys
import threading
from array import array
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from benchmark.run import PAYROLL_REPLY, saved_replies
from unitedstats.answer_check import compare
from unitedstats.answer_check.schemas import CitedFigure, ReadObservation, ReadSeries
from unitedstats.answer_check.tools import check_answer
from unitedstats.archive.files import BY_ID
from unitedstats.census.questions import months
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.phillyfed import client, constants, files, gdp
from unitedstats.phillyfed.tools import (
    phillyfed_get_gdp_revisions,
    phillyfed_get_payroll_revisions,
)
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

TOOL = "phillyfed_get_payroll_revisions"
GDP = "phillyfed_get_gdp_revisions"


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


# GDP


def growth(*args, **kwargs):
    return asyncio.run(phillyfed_get_gdp_revisions(*args, **kwargs))


def estimates(result, quarter):
    found = next(q for q in result.quarters if q.quarter == quarter)
    return [(v.vintage, v.estimate, v.growth) for v in found.versions]


def test_the_estimates_of_a_quarter():
    result = growth(["2026-Q3"])
    # BEA's releases of October 29 and November 25, 2026.
    assert estimates(result, "2026-Q3") == [
        ("2026-11", "first", 3.4),
        ("2026-12", "second", 4.3),
    ]
    assert result.quarters[0].revision == 0.9
    assert any("Do not call these figures current" in w for w in result.warnings)


def test_an_older_quarter_ends_with_the_newest_version():
    found = estimates(growth(["2024-Q2"]), "2024-Q2")
    assert [(v, e) for v, e, _ in found] == [
        ("2024-08", "first"),
        ("2024-09", "second"),
        ("2024-10", "third"),
        ("2026-12", None),
    ]


def test_a_quarter_published_late_has_no_usual_estimates():
    # The shutdown of October 2025 moved the first estimate to December 23.
    result = growth(["2025-Q3"])
    found = estimates(result, "2025-Q3")
    assert found[0][:2] == ("2026-01", None)
    assert {e for _, e, _ in found} == {None}
    assert any("later than usual" in w for w in result.warnings)


def test_growth_as_it_stood_in_a_month():
    result = growth(as_of="2026-11")
    assert [q.quarter for q in result.quarters][-1] == "2026-Q3"
    assert estimates(result, "2026-Q3") == [("2026-11", "first", 3.4)]
    with pytest.raises(NotFound, match="ends in the middle of 2026-12"):
        growth(as_of="2027-01")
    with pytest.raises(NotFound, match="No figure for 2026-Q3"):
        growth(["2026-Q3"], as_of="2026-10")


def test_every_version_of_gdp_changes_the_growth():
    found = [g for _, _, g in estimates(growth(["2024-Q1"], None, True), "2024-Q1")]
    assert len(found) > 3
    assert all(a != b for a, b in itertools.pairwise(found))


def test_growth_next_to_a_rounding_boundary():
    # The levels of the second estimate of 2024-Q1. BEA published 1.3.
    column = array("d", [22679.3, 22749.8])
    assert (gdp.growth(column, 1), gdp.or_rounded(column, 1)) == (1.2, 1.3)
    assert gdp.or_rounded(array("d", [22679.3, 22751.0]), 1) is None
    series = ReadSeries({"2024-Q1": ReadObservation(1.2, or_rounded=1.3)}, "Percent")

    def checked(value):
        figure = CitedFigure(
            value=value, period="2024-Q1", source="phillyfed", unit="percent"
        )
        found = compare._find_match(compare.read_cited(figure), figure, series, "level")
        return found and (found.full, bool(found.note))

    assert checked("1.2") == (1.2, False) and checked("1.3") == (1.3, True)
    assert checked("1.1") is None and checked("1.4") is None


def test_gdp_was_gnp():
    assert (gdp.measure("1991-11"), gdp.measure("1991-12")) == ("GNP", "GDP")


@pytest.mark.parametrize(
    "arguments",
    [
        {"quarters": ["2026-09"]},
        {"quarters": ["2026-Q5"]},
        {"as_of": "2026-Q3"},
        {"as_of": "2026-11", "every_version": True},
        {"quarters": [f"{y}-Q{q}" for y in range(2000, 2006) for q in range(1, 5)]},
    ],
)
def test_bad_gdp_arguments(arguments):
    with pytest.raises(InvalidInput):
        growth(**arguments)
    with pytest.raises(InvalidInput):
        reproduce_code(GDP, arguments)


def test_the_file_of_another_series_is_refused():
    with pytest.raises(UpstreamError, match="unknown column"):
        files.parse(PAYROLL_REPLY.read_bytes(), "ROUTPUT")


def check_growth(value, month):
    figure = CitedFigure(
        value=value,
        period="2026-Q3",
        series_id=f"gdp-growth/{month}",
        source="phillyfed",
        unit="percent",
    )
    question = "What was the first estimate of GDP growth in the third quarter of 2026?"
    return asyncio.run(check_answer(question, [figure]))


def test_check_answer_reads_past_growth():
    assert check_growth("3.4", "2026-11").confirmed == [0]
    assert [p.check for p in check_growth("4.3", "2026-11").problems] == ["value"]
    second = check_growth("4.3", "2026-12")
    assert second.confirmed == [0]
    assert any("first published in 2026-11" in n.note for n in second.notes)


@pytest.mark.parametrize(
    "question, arguments",
    [
        (
            "What was the advance estimate of GDP for the second quarter of 2026?",
            {"quarters": ["2026-Q2"]},
        ),
        ("How has GDP been revised?", {}),
        (
            "¿Cuál fue la primera estimación del PIB del tercer trimestre de 2026?",
            {"quarters": ["2026-Q3"]},
        ),
        ("How fast did GDP grow in the third quarter of 2026?", None),
    ],
)
def test_plans_for_gdp(question, arguments):
    assert planned(question, GDP) == arguments
    # It never stands in for the current figure.
    assert any("GDP" in gap.label for gap in plan_query(question).not_covered)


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


def planned(question, tool=TOOL):
    steps = [s for topic in plan_query(question).topics for s in topic.steps]
    return next((s.arguments for s in steps if s.tool == tool), None)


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
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments",
    [
        (TOOL, {}),
        (TOOL, {"months": ["2023-12", "2024-03", "2025-09"]}),
        (TOOL, {"months": ["2024-03"], "every_version": True}),
        (TOOL, {"as_of": "2025-10"}),
        (GDP, {}),
        (GDP, {"quarters": ["2021-Q4", "2025-Q3"]}),
        (GDP, {"quarters": ["2024-Q1"], "every_version": True}),
        (GDP, {"as_of": "2025-11"}),
    ],
)
def test_scripts_give_what_the_tool_gives(language, tool, arguments, url, tmp_path):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if runner is None:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    assert constants.FOLDER in code
    script = tmp_path / "script"
    script.write_text(code.replace(constants.FOLDER, url) + SAVE[language])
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
    if tool == TOOL:
        wanted = [
            {"month": m.month, **v.model_dump()}
            for m in revisions(**arguments).months
            for v in m.versions
        ]
    else:
        wanted = [
            {"quarter": q.quarter, **v.model_dump(exclude={"estimate"})}
            for q in growth(**arguments).quarters
            for v in q.versions
        ]
    assert len(rows) == len(wanted)
    for row, expected in zip(rows, wanted, strict=True):
        for name, value in expected.items():
            if isinstance(value, int | float):
                assert float(row[name]) == pytest.approx(value), name
            else:
                assert row[name] == ("NA" if value is None else value), name
