"""Offline tests of the credit union tools, from NCUA's Call Report files."""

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
from ncua_files import FOLDER, PAGE_HTML, PATHS, TABLES, archive

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.calc.adjust import price_months
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.ncua import checks, files, units
from unitedstats.ncua.constants import PAGE, SITE
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

URLS = {quarter: SITE + FOLDER + path for quarter, path in PATHS.items()}
SERVED = {PAGE: PAGE_HTML} | {URLS[quarter]: archive(quarter) for quarter in TABLES}
NEWEST = URLS["2026-Q3"]


@pytest.fixture(autouse=True)
def served(monkeypatch):
    cache.clear()
    content = dict(SERVED)

    async def get(url):
        return Download(content[url], datetime(2026, 12, 25, tzinfo=UTC))

    monkeypatch.setattr(files, "get_file", get)
    monkeypatch.setattr(files, "get_page", get)
    yield content
    cache.clear()


def run(coroutine):
    return asyncio.run(coroutine)


def says(result, text):
    return any(text in warning for warning in result.warnings)


def test_newest_quarters_of_the_nation():
    result = run(units.get_totals(end="2026-Q3"))
    assert [row.quarter for row in result.rows][:3] == ["2026-Q3", "2025-Q4", "2025-Q3"]
    assert result.rows[0].model_dump() == {
        "place": "United States",
        "quarter": "2026-Q3",
        # MembersAlliance has no federal insurance.
        "credit_unions": 4,
        "federal": 3,
        "state_chartered": 1,
        "members": 18_534_827,
        "assets": 254_919_460_619,
        "shares_and_deposits": 216_316_904_679,
        "loans": 183_828_365_397,
        "net_income_year_to_date": 1_750_160_896,
        "net_income_annual_rate": 2_333_547_861,
    }
    assert says(result, "also has 1 in the whole country")
    assert says(result, "Net income since January 1")
    assert not says(result, "A state's total")
    assert "2022-Q1 to 2026-Q3" in result.citation
    assert "retrieved 2026-12-25" in result.citation
    assert result.provenance.url == PAGE


def test_the_state_changes_from_the_address_to_the_charter():
    result = run(units.get_totals(["DC", "Virginia"], "quarter", "2022-Q1", "2022-Q2"))
    counts = {(row.place, row.quarter): row.credit_unions for row in result.rows}
    assert counts == {
        ("Virginia", "2022-Q2"): 2,
        ("Virginia", "2022-Q1"): 1,
        ("District of Columbia", "2022-Q1"): 1,
    }
    assert says(result, "Wright Patman")
    assert says(result, "Missing in the totals: District of Columbia, 2022-Q2.")
    assert not says(result, "loans include")


def test_many_places_give_one_quarter():
    result = run(units.get_totals(["all states"]))
    assert [row.place for row in result.rows] == ["Virginia", "Washington", "Texas"]
    assert {row.quarter for row in result.rows} == {"2026-Q3"}
    assert result.provenance.url == NEWEST
    assert not says(result, "later summaries revise")


def test_years_are_fourth_quarters():
    result = run(units.get_totals(frequency="year", start="2025", end="2025"))
    assert [row.quarter for row in result.rows] == ["2025-Q4"]
    row = result.rows[0]
    assert row.net_income_annual_rate == row.net_income_year_to_date
    assert says(result, "later summaries revise")
    with pytest.raises(NotFound, match="once its fourth quarter is out"):
        run(units.get_totals(frequency="year", start="2026"))


def test_old_files_have_other_names_and_no_trade_names():
    result = run(units.get_totals(["US"], "quarter", "2013", "2022-Q1"))
    assert [row.quarter for row in result.rows] == ["2022-Q1", "2013-Q2"]
    assert result.rows[1].assets == 72_209_592_975
    assert says(result, "loans include")
    assert not says(result, "Wright Patman")


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"places": ["Ontario"]}, "not a place"),
        ({"start": "2026-09"}, "not a quarter"),
        ({"start": "2026-Q3", "end": "2025-Q3"}, "after the end"),
        ({"start": "2005"}, "start in 2008-Q1"),
        ({"places": ["all states"], "start": "2013"}, "324 rows"),
    ],
)
def test_bad_requests(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        run(units.get_totals(**arguments))


@pytest.mark.parametrize(
    "arguments, charters",
    [
        ({}, [5536, 62604, 8111, 8797, 81402]),
        ({"limit": 2}, [5536, 62604]),
        ({"state": "VA"}, [5536, 8797]),
        ({"state": "all states", "limit": 1}, [5536]),
        ({"name": "Navy Federal Credit Union"}, [5536]),
        ({"name": "navyfederal"}, [5536]),
        ({"name": "BECU"}, [62604]),
        ({"name": "Randolph Brooks FCU"}, [8111]),
        ({"name": "8111"}, [8111]),
        ({"name": "Boeing Employees' Credit Union"}, [62604]),
    ],
)
def test_search(arguments, charters):
    result = run(units.search(**arguments))
    assert [one.charter for one in result.credit_unions] == charters
    assert says(result, "no federal insurance") == (81402 in charters)


def test_one_credit_union():
    result = run(units.search("becu", quarter="2025-Q4"))
    assert result.quarter == "2025-Q4" and result.total == 1
    assert result.credit_unions[0].model_dump() == {
        "charter": 62604,
        "name": "BOEING EMPLOYEES",
        "other_names": ["BECU"],
        "city": "TUKWILA",
        "state": "Washington",
        "kind": "state-chartered, federally insured",
        "members": 1_558_284,
        "assets": 29_364_423_619,
        "shares_and_deposits": 25_761_296_176,
        "loans": 20_492_582_254,
        "net_income_year_to_date": 172_929_633,
    }


@pytest.mark.parametrize(
    "arguments, error",
    [
        ({"name": "Chase"}, NotFound),
        ({"quarter": "2020-Q4"}, NotFound),
        ({"name": "!"}, InvalidInput),
        ({"limit": 0}, InvalidInput),
        ({"state": "Quebec"}, InvalidInput),
    ],
)
def test_search_errors(arguments, error):
    with pytest.raises(error):
        run(units.search(**arguments))


def test_a_blank_figure_is_not_a_zero(served):
    table = TABLES["2026-Q3"].replace("|131870443\n", "|\n")
    served[NEWEST] = archive("2026-Q3", table)
    assert says(
        run(units.get_totals(["WA"], end="2026-Q3")), "BOEING EMPLOYEES, 2026-Q3"
    )
    found = run(units.search("becu")).credit_unions[0]
    assert found.net_income_year_to_date is None


@pytest.mark.parametrize(
    "content",
    [
        b"<html>",
        archive("2025-Q4"),
        archive("2026-Q3", TABLES["2026-Q3"].replace("|VA|VA|1|", "|VA|VA|9|")),
    ],
    ids=["not a ZIP", "another quarter", "a new type"],
)
def test_a_changed_file_is_an_error(served, content):
    served[NEWEST] = content
    with pytest.raises(UpstreamError, match="unexpected layout"):
        run(units.search())


def test_a_page_without_files_is_an_error(served):
    served[PAGE] = b"<html>"
    with pytest.raises(UpstreamError, match="no longer links"):
        run(units.get_totals())


def cite(series_id, value, period, **more):
    return CitedFigure(
        source="ncua", series_id=series_id, value=value, period=period, **more
    )


def test_check_answer():
    result = run(
        check_answer(
            "How big are credit unions?",
            [
                cite(
                    "assets/United States", "254.9", "2026-Q3", unit="billion dollars"
                ),
                cite("credit_unions/Virginia", "2", "2026-Q3"),
                cite("members/62604", "1,558,284", "2025"),
                cite(
                    "assets/5536",
                    "5.2",
                    "2026-Q3",
                    unit="percent",
                    measure="percent_change_12_months",
                ),
                cite("loans/Texas", "13.1", "2026-Q3", unit="million dollars"),
                cite("deposits/Texas", "1", "2026-Q3"),
                cite("assets/1", "1", "2026-Q3"),
                cite("assets/all states", "1", "2026-Q3"),
            ],
        )
    )
    assert result.confirmed == [0, 1, 2, 3]
    assert [(p.figure, p.check) for p in result.problems] == [
        (4, "scale"),
        (5, "series"),
        (6, "series"),
        (7, "series"),
    ]


def test_one_check_reads_a_limited_number_of_files(monkeypatch):
    monkeypatch.setattr(checks, "MAX_QUARTERS", 2)
    result = run(
        check_answer(
            "Credit unions?",
            [
                cite("credit_unions/US", "4", "2025-Q4"),
                cite("credit_unions/US", "4", "2025-Q3"),
                cite("credit_unions/Texas", "1", "2013-Q2"),
            ],
        )
    )
    assert result.confirmed == []


def test_amounts_are_those_of_the_last_day():
    assert price_months("ncua", "assets/Texas", "2026-Q3") == ["2026-09"]
    income = price_months("ncua", "net_income_year_to_date/Texas", "2025")
    assert len(income) == 12


TOTALS, SEARCH = "ncua_get_credit_union_totals", "ncua_search_credit_unions"


@pytest.mark.parametrize(
    "question, steps",
    [
        ("How many credit unions are there?", [(TOTALS, {}), (SEARCH, {})]),
        (
            "How many credit union members were there in 2020?",
            [
                (TOTALS, {"start": "2020", "end": "2020", "frequency": "year"}),
                (SEARCH, {}),
            ],
        ),
        (
            "Credit union deposits in Ohio in the third quarter of 2024",
            [
                (TOTALS, {"places": ["Ohio"], "start": "2024-Q3", "end": "2024-Q3"}),
                (SEARCH, {"state": "Ohio"}),
            ],
        ),
        (
            "Which state lost the most credit unions since 2015?",
            [
                (
                    TOTALS,
                    {
                        "places": ["all states"],
                        "start": "2015",
                        "end": "2015",
                        "frequency": "year",
                    },
                ),
                (TOTALS, {"places": ["all states"], "frequency": "year"}),
                (SEARCH, {}),
            ],
        ),
        ("How many members does PenFed have?", [(SEARCH, {"name": "PenFed"})]),
    ],
)
def test_plans(question, steps):
    topics = plan_query(question).topics
    assert [(s.tool, s.arguments) for t in topics for s in t.steps] == steps


def test_the_current_year_is_asked_by_quarter():
    year = datetime.now(UTC).year
    steps = plan_query(f"How many credit unions are there in {year}?").topics[0].steps
    assert steps[0].arguments == {"start": f"{year}-Q1", "end": f"{year}-Q4"}


@pytest.mark.parametrize(
    "question, prefixes",
    [
        ("How many banks are there in Ohio?", {"fdic_"}),
        ("Which banks failed in 2023?", {"fdic_"}),
        ("How big is Wells Fargo?", {"fdic_"}),
        ("Did any credit unions fail in 2023?", {"ncua_"}),
        ("How much do credit unions lend?", {"ncua_"}),
        (
            "Do banks or credit unions have more assets? How many banks?",
            {"fdic_", "ncua_"},
        ),
    ],
)
def test_banks_and_credit_unions_have_their_own_tools(question, prefixes):
    plan = plan_query(question)
    assert {s.tool[:5] for t in plan.topics for s in t.steps} == prefixes
    assert plan.not_covered == []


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


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"places": ["DC", "VA", "US"], "start": "2013", "end": "2022-Q2"},
        {"places": ["all states"]},
        {"frequency": "year"},
    ],
)
def test_script_gives_the_rows_of_the_tool(fake_server, tmp_path, language, arguments):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if not runner:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(TOTALS, arguments, language).scripts[0].code
    save = {
        "python": '\ndata.write_csv("out.csv")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
    }
    path = tmp_path / "script"
    path.write_text(code.replace(SITE, fake_server) + save[language], encoding="utf-8")
    done = subprocess.run(
        [runner, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        rows = [
            {
                k: v if k in ("place", "quarter") else round(float(v))
                for k, v in r.items()
            }
            for r in csv.DictReader(file)
        ]
    ours = run(units.get_totals(**arguments)).rows
    assert rows == [
        {k: v for k, v in row.model_dump().items() if k in rows[0]} for row in ours
    ]
    assert len(rows[0]) == 10


def test_scripts_refuse_what_the_tool_refuses():
    with pytest.raises(InvalidInput, match="not a place"):
        reproduce_code(TOTALS, {"places": ['x"\nimport os']})
