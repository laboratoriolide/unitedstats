"""Offline tests on small copies of DHS's tables of refugees, asylum and removals."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

import pytest
from dhs_flow_files import FILE, LINKS, METRICS, OLDER, PAGES, SHEETS, page, workbook

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.dhs import flow_tables, flow_tools, flows
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(autouse=True)
def asked(monkeypatch):
    cache.clear()
    urls = []

    async def get(url):
        urls.append(url)
        return Download(PAGES[url], datetime(2026, 12, 25, tzinfo=UTC))

    monkeypatch.setattr(flow_tables, "get_page", get)
    monkeypatch.setattr(flow_tables, "get_file", get)
    return urls


def protection(kind, *names, **arguments):
    call = flow_tools.dhs_get_refugees_and_asylum(
        kind, list(names) or None, **arguments
    )
    return asyncio.run(call)


def removals(*names, **arguments):
    call = flow_tools.dhs_get_removals_and_returns(list(names) or None, **arguments)
    return asyncio.run(call)


def counts(result):
    return {
        (n.nationality, p.period): p.counts
        for n in result.nationalities
        for p in n.periods
    }


def test_refugees_by_nationality():
    result = protection("refugees", "Total", "afghanistan", "Africa", start_year=2024)
    # The same as in DHS's flow report on refugees in 2024.
    assert counts(result) == {
        ("Total", "FY2024"): {"refugee_arrivals": 100_060},
        ("Afghanistan", "FY2024"): {"refugee_arrivals": 14_680},
        ("Africa", "FY2024"): {"refugee_arrivals": 34_100},
    }
    assert "outside the US" in result.definitions["refugee_arrivals"]
    assert "2024 Yearbook" in result.citation and "Tables 13, 14" in result.citation


def test_the_largest_nationalities_come_without_regions_or_leftovers():
    names = [n.nationality for n in protection("refugees").nationalities]
    assert names[:3] == ["Total", "Afghanistan", "Venezuela"]
    assert not {"Asia", "Africa", "Unknown", "All other countries"} & set(names)


def test_asylum_of_one_nationality_is_the_sum_of_its_parts():
    found = counts(protection("asylum", "Total", "Venezuela", start_year=2024))
    assert found["Total", "FY2024"] == {
        "asylum_grants": 68_170,
        "affirmative_asylum": 35_840,
        "defensive_asylum": 32_330,
    }
    assert found["Venezuela", "FY2024"]["asylum_grants"] == 1_030 + 2_680


def test_removals_and_returns_are_kept_apart():
    result = removals("Total", "Mexico", start_year=2023, end_year=2023)
    assert counts(result) == {
        ("Total", "FY2023"): {
            "removals": 183_360,
            "enforcement_returns": 289_070,
            "administrative_returns": 154_480,
            "title_42_expulsions": 579_080,
            "all_repatriations": 1_205_990,
        },
        # The table of all removals, not the ones by criminal record after it.
        ("Mexico", "FY2023"): {
            "removals": 88_650,
            "enforcement_returns": 150_550,
            "administrative_returns": 7_750,
            "title_42_expulsions": None,
            "all_repatriations": None,
        },
    }
    assert result.definitions.keys() == result.nationalities[0].periods[0].counts.keys()
    assert any("not a category" in warning for warning in result.warnings)
    assert "Key" not in result.citation


def test_not_available_and_not_applicable_are_null_and_not_zero():
    found = counts(removals("Total", start_year=1892, end_year=1892))
    assert found["Total", "FY1892"] == {
        "removals": 2_800,
        "enforcement_returns": None,
        "administrative_returns": None,
        "title_42_expulsions": None,
        "all_repatriations": 2_800,
    }
    assert [flow_tables._number(c) for c in ("D", "X", "NA", "-", "0")] == [
        *[None] * 4,
        0,
    ]


def test_years_after_the_yearbook_are_preliminary():
    result = removals("Total", start_year=2023)
    newest, whole, final = result.nationalities[0].periods
    assert (newest.period, newest.months) == ("FY2025", "2024-10 to 2024-11")
    assert (whole.counts["removals"], whole.months) == (329_990, None)
    assert newest.preliminary and whole.preliminary and not final.preliminary
    # The workbook has another figure for a year of the yearbook.
    assert final.counts["removals"] == 183_360
    assert any("177,540" in warning for warning in result.warnings)
    assert any("end in 2024-11" in warning for warning in result.warnings)
    assert "Repatriations, data through 2024-11" in result.citation


def test_months_belong_to_the_fiscal_year_that_ends_in_september():
    found = counts(removals("Total", "Mexico", frequency="month", start_year=2024))
    months = [period for name, period in found if name == "Total"]
    assert (months[0], months[-1], len(months)) == ("2024-11", "2023-10", 14)
    # The same as in the monthly tables of DHS.
    assert found["Total", "2024-09"]["removals"] == 21_020
    assert found["Mexico", "2024-10"]["removals"] == 21_970
    assert found["Mexico", "2024-11"]["enforcement_returns"] == 3_280
    # A row that is not there is not a zero.
    assert found["Mexico", "2024-09"]["administrative_returns"] is None


def test_regions_are_only_in_the_yearbook():
    with pytest.raises(NotFound, match="Africa"):
        removals("Africa", frequency="month")
    with pytest.raises(NotFound, match="to FY2023"):
        removals("Africa", start_year=2024)
    assert removals("Africa").nationalities[0].periods[0].period == "FY2023"


def test_years_without_figures():
    with pytest.raises(InvalidInput, match="1892 to 2025"):
        removals(start_year=2026)
    # So few that DHS does not name them.
    with pytest.raises(NotFound, match="Mexico.*All other countries"):
        protection("refugees", "Mexico")
    assert any(
        "15 months" in w for w in removals(start_year=1976, end_year=1976).warnings
    )


def test_pages_are_read_once(asked):
    removals()
    assert len(asked) == 6
    again = removals("Ecuador")
    assert len(asked) == 6 and again.provenance.cached


def test_newest_workbook():
    assert flow_tables.newest_workbook(LINKS.decode()).endswith(FILE)
    second = FILE.replace(".xlsx", "_v2.xlsx")
    # October of a fiscal year comes before its September.
    assert flow_tables.newest_workbook(
        f'{LINKS.decode()}<a href="{FILE.replace("m11", "m09")}">'
    ).endswith("fy25m09.xlsx")
    links = f'<a href="{second}"></a>{LINKS.decode()}'
    assert flow_tables.newest_workbook(links).endswith("fy25m11_v2.xlsx")
    for odd in (OLDER.replace("fy24m09", "2024"), f"https://example.com{FILE}"):
        with pytest.raises(UpstreamError, match="unexpected address"):
            flow_tables.newest_workbook(f'{LINKS.decode()}<a href="{odd}"></a>')
    with pytest.raises(UpstreamError, match="no workbook"):
        flow_tables.newest_workbook("<html></html>")


def test_a_changed_layout_is_an_error(monkeypatch):
    with pytest.raises(UpstreamError, match="layout"):
        flow_tables.totals(
            flow_tables.parse_page(page("Year | Sum\n2024 | 1")), flows.REFUGEES.columns
        )
    with pytest.raises(UpstreamError, match="unexpected rows"):
        flow_tables.parse_page(page("Year | Number\n2024 | 1\n2024 | 2"))
    with pytest.raises(UpstreamError, match="layout"):
        flow_tables.nationalities(
            flow_tables.parse_page(page("Year | Number\n2024 | 1"))
        )
    renamed = {n: t.replace("Removals", "Deportations") for n, t in SHEETS.items()}
    with pytest.raises(UpstreamError, match="layout"):
        flow_tables.parse_workbook(workbook(renamed))
    with pytest.raises(UpstreamError, match="layout"):
        flow_tables.parse_workbook(b"not a workbook")


@pytest.mark.parametrize(
    "question, tool, arguments",
    [
        (
            "How many Ecuadorians were deported in 2023?",
            "dhs_get_removals_and_returns",
            {
                "nationalities": ["Total", "Ecuador"],
                "start_year": 2023,
                "end_year": 2023,
            },
        ),
        (
            "How many Mexicans were deported in October 2024?",
            "dhs_get_removals_and_returns",
            {
                "nationalities": ["Total", "Mexico"],
                "frequency": "month",
                "start_year": 2025,
                "end_year": 2025,
            },
        ),
        (
            "How many people were deported in 2025?",
            "dhs_get_removals_and_returns",
            {"start_year": 2024, "end_year": 2025},
        ),
        (
            "How many Afghans were granted asylum in 2024?",
            "dhs_get_refugees_and_asylum",
            {
                "kind": "asylum",
                "nationalities": ["Total", "Afghanistan"],
                "start_year": 2024,
                "end_year": 2024,
            },
        ),
    ],
)
def test_plans(question, tool, arguments):
    plan = plan_query(question)
    assert [(s.tool, s.arguments) for t in plan.topics for s in t.steps] == [
        (tool, arguments)
    ]


def check(series_id, value, period, **more):
    figure = CitedFigure(
        source="dhs", series_id=series_id, value=value, period=period, **more
    )
    return asyncio.run(
        check_answer("How many in fiscal 2023, 2024 and October 2024?", [figure])
    )


@pytest.mark.parametrize(
    "series_id, value, period",
    [
        ("refugee_arrivals/Afghanistan", "14,680", "FY2024"),
        ("asylum_grants/Total", "68,170", "FY2024"),
        ("defensive_asylum/venezuela", "2,680", "FY2024"),
        ("removals/Mexico", "88,650", "FY2023"),
        ("removals/Mexico", "21,970", "2024-10"),
        ("removals/Haiti", "820", "FY2024"),
        ("removals/Africa", "1,270", "FY2023"),
        ("title_42_expulsions/Total", "579,080", "FY2023"),
    ],
)
def test_check_answer_confirms(series_id, value, period):
    result = check(series_id, value, period)
    assert result.confirmed == [0], result.problems


@pytest.mark.parametrize(
    "series_id, value, period, problem",
    [
        # Every removal and return, given as removals.
        ("removals/Total", "626,910", "FY2023", "value"),
        ("removals/Narnia", "1", "FY2023", "series"),
        ("title_42_expulsions/Mexico", "1", "FY2023", "not_published"),
        ("refugee_arrivals/Total", "1", "FY2025", "not_published"),
    ],
)
def test_check_answer_reports(series_id, value, period, problem):
    result = check(series_id, value, period)
    assert problem in [p.check for p in result.problems], result


@pytest.fixture(scope="module")
def server():
    served = {urlsplit(url).path: content for url, content in PAGES.items()}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(served[self.path])

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


CASES = [
    ("dhs_get_refugees_and_asylum", {"kind": "refugees"}),
    ("dhs_get_refugees_and_asylum", {"kind": "asylum", "start_year": 2023}),
    ("dhs_get_removals_and_returns", {}),
    ("dhs_get_removals_and_returns", {"start_year": 1892, "end_year": 2009}),
    ("dhs_get_removals_and_returns", {"frequency": "month", "start_year": 2024}),
]


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool, arguments", CASES)
def test_scripts_match_the_tool(tool, arguments, language, server, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    code = code.replace("https://ohss.dhs.gov", server)
    path = tmp_path / "script"
    path.write_text(code + SAVE[language], encoding="utf-8")
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        rows = {
            (r["nationality"], r["period"], r["kind"]): int(r["count"])
            for r in csv.DictReader(file)
        }
    result = getattr(flow_tools, tool)(**arguments)
    found = {
        (name, period, kind): count
        for (name, period), kinds in counts(asyncio.run(result)).items()
        for kind, count in kinds.items()
        if count is not None and not (kind == "asylum_grants" and name != "Total")
    }
    # The scripts have every nationality; without names the tool has the largest.
    assert found and found.items() <= rows.items()
    assert {period for _, period, _ in rows} == {period for _, period, _ in found}


def test_scripts_never_hold_text_of_the_caller():
    arguments = {"nationalities": ["Ecuador'); stop('x"]}
    for script in reproduce_code("dhs_get_removals_and_returns", arguments).scripts:
        assert "stop('x" not in script.code
    assert METRICS in script.code
