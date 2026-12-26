"""Offline tests of SNAP, from USDA's Food and Nutrition Administration."""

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
from snap_files import COSTS, FOLDER, PAGE_HTML, TABLES, lines, monthly_zip, xlsx

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.fna import files, snap
from unitedstats.fna.constants import PAGE, SITE
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

ZIP = SITE + FOLDER + "snap-zip-fy69tocurrent-12.zip"
SERVED = {
    PAGE: PAGE_HTML,
    ZIP: monthly_zip(),
    SITE + FOLDER + "snap-annualsummary-12.xlsx": xlsx(COSTS),
}


@pytest.fixture(autouse=True)
def served(monkeypatch):
    cache.clear()
    content = dict(SERVED)

    async def get(url):
        return Download(content[url], datetime(2026, 12, 24, tzinfo=UTC))

    monkeypatch.setattr(files, "get_file", get)
    monkeypatch.setattr(files, "get_page", get)
    yield content
    cache.clear()


def run(coroutine):
    return asyncio.run(coroutine)


def says(result, text):
    return any(text in warning for warning in result.warnings)


def test_newest_years_of_the_nation():
    result = run(snap.get_snap())
    assert [row.period for row in result.rows] == ["FY2026", "FY2025"]
    assert result.rows[1].model_dump() == {
        "place": "United States",
        "period": "FY2025",
        "persons": 42_142_184,
        "households": 22_580_311,
        "benefits": 95_718_258_444,
        "benefit_per_person": 189.28,
        "benefit_per_household": 353.25,
        "months": 12,
    }
    assert result.data_as_of == "2026-12-11"
    assert "data as of 2026-12-11" in result.citation
    assert says(result, "preliminary") and says(result, "Pandemic EBT")
    assert not says(result, "not over") and not says(result, "shutdown")


def test_months_default_to_a_year_and_the_month_before_it():
    result = run(snap.get_snap(["CT"], "month"))
    assert [r.period for r in result.rows][::12] == ["2026-09", "2025-09"]
    assert result.rows[0].persons == 296_988
    assert result.rows[0].benefits == 56_856_003


def test_old_files_have_other_columns():
    result = run(snap.get_snap(["Connecticut"], "month", "1988-10", "1988-10"))
    row = result.rows[0]
    assert (row.households, row.persons, row.benefits) == (40_621, 108_805, 4_289_088)
    assert (row.benefit_per_household, row.benefit_per_person) == (105.59, 39.42)
    assert result.data_as_of == "2015-01-15"
    assert not says(result, "preliminary")


def test_the_shutdown_months_are_read_and_explained():
    result = run(snap.get_snap(None, "month", "2019-01", "2019-03"))
    assert [r.persons for r in result.rows] == [37_664_927, 7_422_273, 40_627_707]
    assert says(result, "shutdown")
    assert says(run(snap.get_snap(None, "fiscal_year", "2019", "FY2019")), "shutdown")
    assert not says(run(snap.get_snap(None, "month", "2019-05", "2019-06")), "shutdown")


def test_all_states_gives_the_newest_period():
    result = run(snap.get_snap(["all states"], "month"))
    # The fillers have no months, so Connecticut is alone and the rest are named.
    assert [(r.place, r.period) for r in result.rows] == [("Connecticut", "2026-09")]
    assert says(result, "no figure for Alabama 2026-09")
    yearly = run(snap.get_snap(["all states"]))
    assert len(yearly.rows) == 53
    assert yearly.rows[0].place == "Connecticut"


def test_a_year_that_is_not_over(served):
    two_months = "\n".join(TABLES[2026, "US Summary"].strip().split("\n")[:2])
    total = "Total|21745023|40335742|15492249907|356.2|192.0"
    tables = TABLES | {(2026, "US Summary"): f"{two_months}\n{total}"}
    served[ZIP] = monthly_zip(tables)
    result = run(snap.get_snap())
    assert result.rows[0].months == 2
    assert says(result, "FY2026 is not over: it covers 2 of 12 months")


@pytest.mark.parametrize(
    "arguments, message",
    [
        ((["Puerto Rico"],), "has no SNAP"),
        ((["Ontario"],), "not in USDA's file"),
        ((None, "fiscal_year", "2025-10"), "not a fiscal year"),
        ((None, "month", "October 2025"), "not a month"),
        ((None, "fiscal_year", "2026", "2025"), "start is after end"),
        ((None, "fiscal_year", "1980"), "fna_get_snap_costs"),
        ((["all states"], "month", "2025-10"), "the limit is 450"),
    ],
)
def test_bad_requests(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        run(snap.get_snap(*arguments))


def test_dates_after_the_newest_file():
    with pytest.raises(NotFound, match="1989 to 2026"):
        run(snap.get_snap(None, "month", "2026-12"))


def test_a_state_that_disappears_is_an_error():
    rows = [["Tejas"] if row == ["Texas"] else row for row in lines(2026)]
    with pytest.raises(UpstreamError, match="no figures for Texas"):
        files.parse_year(xlsx(rows), "FY26.xlsx", 2026)


@pytest.mark.parametrize("old, new", [("Cost", "Amount"), ("Oct 2025", "Oct 2024")])
def test_a_changed_layout_is_an_error(old, new):
    rows = [[new if cell == old else cell for cell in row] for row in lines(2026)]
    with pytest.raises(UpstreamError, match="unexpected layout"):
        files.parse_year(xlsx(rows), "FY26.xlsx", 2026)


def test_a_missing_link_is_an_error(served):
    served[PAGE] = b"<html></html>"
    with pytest.raises(UpstreamError, match="no longer links"):
        run(snap.get_snap())


def test_costs():
    result = run(snap.get_costs())
    assert [r.period for r in result.rows] == ["FY2025", "FY2024", "FY2023", "FY2019"]
    assert result.rows[0].total_costs == 102_562.56
    assert result.rows[0].other_costs == 6_844.3
    assert result.data_as_of == "2026-12-11"
    old = run(snap.get_costs(1980, 1985))
    assert [r.period for r in old.rows] == ["FY1982"]
    assert says(old, "Puerto Rico")
    assert not says(old, "annual summary")
    with pytest.raises(NotFound, match="1969 to 2025"):
        run(snap.get_costs(2027))


def test_costs_must_add_up():
    rows = [*COSTS[:3], [2025, 42142.2, 189.28, 95718.26, 6844.3, 99999]]
    with pytest.raises(UpstreamError, match="does not add up for 2025"):
        files.parse_costs(xlsx(rows))


def test_check_answer():
    figures = [
        ("snap/persons/US", "FY2025", "42.1", "million people", None),
        ("snap/persons/US", "FY2025", "48.2", "million people", "value"),
        ("snap/persons/Connecticut", "2026-09", "296,988", None, None),
        ("snap/benefits/US", "FY2025", "95.7", "billion dollars", None),
        ("snap-costs/total_costs", "FY2025", "102.6", "billion dollars", None),
        # The benefits are not the whole cost.
        ("snap-costs/total_costs", "FY2025", "95.7", "billion dollars", "value"),
    ]
    result = run(
        check_answer(
            "SNAP in fiscal 2025 and September 2026?",
            [
                CitedFigure(source="fna", series_id=s, period=p, value=v, unit=u)
                for s, p, v, u, _ in figures
            ],
        )
    )
    wrong = {p.figure: p.check for p in result.problems}
    assert wrong == {i: f[4] for i, f in enumerate(figures) if f[4]}
    assert result.confirmed == [0, 2, 3, 4]


@pytest.mark.parametrize("series_id", ["snap/people/US", "snap/persons", "food/x"])
def test_check_answer_explains_a_wrong_id(series_id):
    figure = CitedFigure(source="fna", series_id=series_id, period="FY2025", value=1)
    assert run(check_answer("SNAP?", [figure])).confirmed == []


@pytest.mark.parametrize(
    "question, steps",
    [
        ("How many people get SNAP?", {"fna_get_snap": {}}),
        (
            "How many people in Texas are on food stamps now?",
            {"fna_get_snap": {"places": ["Texas"], "frequency": "month"}},
        ),
        (
            "Which states have the most people on SNAP?",
            {"fna_get_snap": {"places": ["all states"]}},
        ),
        (
            # October is in the next fiscal year, so the month must stay a month.
            "Food stamps in October 2025",
            {
                "fna_get_snap": {
                    "frequency": "month",
                    "start": "2025-10",
                    "end": "2025-10",
                }
            },
        ),
        (
            "How many people were on food stamps in 1975?",
            {"fna_get_snap_costs": {"start_year": 1975, "end_year": 1975}},
        ),
        (
            "How much did the government spend on food stamps in 2024?",
            {
                "fna_get_snap_costs": {"start_year": 2024, "end_year": 2024},
                "fna_get_snap": {"start": "2024", "end": "2024"},
            },
        ),
        (
            "What share of people in New Mexico are on food stamps?",
            {
                "fna_get_snap": {"places": ["New Mexico"]},
                "calc_per_person": {
                    "source": "fna",
                    "series_id": "snap/persons/New Mexico",
                },
            },
        ),
    ],
)
def test_plans(question, steps):
    topics = plan_query(question).topics
    assert {s.tool: s.arguments for t in topics for s in t.steps} == steps


def test_a_cold_snap_is_weather():
    assert not any(
        t.label.startswith("SNAP") for t in plan_query("cold snap in Texas").topics
    )


@pytest.fixture
def fake_server():
    pages = {url.removeprefix(SITE): content for url, content in SERVED.items()}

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


SNAP_COLUMNS = ("place", "period", "persons", "households", "benefits", "months")


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments, columns, length, expected",
    [
        (
            "fna_get_snap",
            {"places": ["CT", "US"], "frequency": "month", "start": "2026-09"},
            SNAP_COLUMNS,
            2,
            ("Connecticut", "2026-09", 296988, 180376, 56856003, 1),
        ),
        (
            "fna_get_snap",
            {"places": ["CT"], "frequency": "month", "start": "1988-10", "end": "1989"},
            SNAP_COLUMNS,
            12,
            ("Connecticut", "1988-10", 108805, 40621, 4289088, 1),
        ),
        (
            "fna_get_snap",
            {"start": "2019"},
            SNAP_COLUMNS,
            3,
            ("United States", "FY2019", 35702472.1667, 17964076, 55622284536, 12),
        ),
        (
            "fna_get_snap_costs",
            {"start_year": 1982, "end_year": 2023},
            ("fiscal_year", "benefits", "total_costs"),
            3,
            (1982, 10208.3, 10836.7),
        ),
    ],
)
def test_script_runs(
    fake_server, tmp_path, language, tool, arguments, columns, length, expected
):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if not runner:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    save = {
        "python": '\ndata.write_csv("out.csv")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
    }
    path = tmp_path / "script"
    path.write_text(code.replace(SITE, fake_server) + save[language])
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

    def plain(value):
        try:
            return round(float(value), 2)
        except ValueError:
            return value

    with open(tmp_path / "out.csv") as file:
        rows = [tuple(plain(row[c]) for c in columns) for row in csv.DictReader(file)]
    assert len(rows) == length
    assert tuple(map(plain, expected)) in rows


def test_scripts_refuse_what_the_tool_refuses():
    with pytest.raises(InvalidInput, match="not in USDA's file"):
        reproduce_code("fna_get_snap", {"places": ['x"\nimport os']})
