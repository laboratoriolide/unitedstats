"""Offline tests, against a stand-in for the FDIC's API (fdic_api.py)."""

import asyncio
import csv
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

import fdic_api
import pytest
from fdic_api import FAILURES, answer

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.fdic import client, industry, tools
from unitedstats.fdic.constants import BASE
from unitedstats.fdic.industry import newest_deposits_year
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    cache.clear()
    made = []

    async def get(url, params):
        made.append(params)
        return answer(url.removeprefix(BASE), params)

    monkeypatch.setattr(client, "get_json", get)
    monkeypatch.setattr(industry, "this_year", lambda: 2026)
    monkeypatch.setattr(industry, "newest_deposits_year", lambda today: 2026)
    return made


def run(tool, **arguments):
    return asyncio.run(getattr(tools, tool)(**arguments))


def test_search_puts_the_large_bank_before_its_small_namesakes(calls):
    result = run("fdic_search_banks", name="Wells Fargo Bank")
    assert [b.cert for b in result.banks] == [3511, 27389, 5146]
    first = result.banks[0]
    assert (first.established, first.closed, first.report_date) == (
        "1870-01-01",
        None,
        "2026-09-30",
    )
    assert "loaded by FDIC on 2026-11-19" in result.citation
    assert run("fdic_search_banks", name="wells  fargo bank").provenance.cached
    assert len(calls) == 1


def test_search_without_a_name_gives_the_largest():
    result = run("fdic_search_banks", limit=2)
    assert [b.cert for b in result.banks] == [628, 3511]
    assert result.total == 4


def test_closed_banks_are_opt_in():
    with pytest.raises(NotFound, match="include_closed"):
        run("fdic_search_banks", name="Silicon Valley Bank")
    result = run("fdic_search_banks", name="Silicon Valley Bank", include_closed=True)
    assert (result.banks[0].open, result.banks[0].closed) == (False, "2023-03-10")
    assert any("last report" in w for w in result.warnings)


def test_search_strips_the_characters_of_the_query_language(calls):
    run("fdic_search_banks", name='wells" OR (fargo)')
    assert calls[0]["search"] == "NAME:wells or fargo"


def test_financials():
    result = run("fdic_get_bank_financials", certs=[24735, 628, 99])
    assert [(r.cert, r.quarter) for r in result.rows] == [
        (24735, "2022-Q4"),
        (628, "2026-Q3"),
        (628, "2026-Q2"),
        (628, "1984-Q1"),
    ]
    assert result.rows[0].uninsured_deposits == 151592000
    assert result.rows[3].uninsured_deposits is None
    assert "No reports in that period for 99." in result.warnings
    result = run("fdic_get_bank_financials", certs=[628], start="2026-Q3")
    assert [r.net_income for r in result.rows] == [13150000]


def test_uninsured_deposits_that_a_bank_does_not_report_are_not_zero():
    result = run("fdic_get_bank_financials", certs=[2208])
    assert result.rows[0].domestic_deposits == 890091
    assert result.rows[0].uninsured_deposits is None
    assert any("do not report uninsured" in w for w in result.warnings)


def test_industry_by_quarter():
    result = run("fdic_get_industry")
    newest = result.rows[0]
    assert (newest.period, newest.institutions) == ("2026-Q3", 4205)
    assert newest.net_income == 84827134
    texas = run("fdic_get_industry", state="texas", end="2026-Q2")
    assert [r.period for r in texas.rows] == ["2026-Q2", "2025-Q4"]
    assert "Texas" in texas.coverage and any("head office" in w for w in texas.warnings)


def test_industry_by_year_covers_commercial_banks_since_1934():
    result = run("fdic_get_industry", frequency="year", end="1935")
    assert [r.period for r in result.rows] == ["1935", "1934"]
    # FDIC writes 0 for what it does not have.
    assert (result.rows[0].branches, result.rows[1].branches) == (3112, None)
    assert result.rows[0].equity is None
    assert "commercial" in result.coverage


def test_failures_count_the_years_without_any():
    result = run("fdic_get_failures", start_year=2022)
    assert [(y.year, y.count) for y in result.years] == [
        (2026, 2),
        (2025, 0),
        (2024, 0),
        (2023, 2),
        (2022, 0),
    ]
    # One of the two has no estimate yet.
    assert result.years[0].estimated_loss is None
    assert result.years[1].estimated_loss == 0
    # FDIC writes 0 for Signature Bank and says the figure is still to come.
    assert result.years[3].estimated_loss is None
    losses = {b.name: b.estimated_loss for b in result.banks}
    assert losses["SIGNATURE BANK"] is None
    assert losses["SILICON VALLEY BANK"] == 18609445.971
    assert [b.date for b in result.banks][:2] == ["2026-11-27", "2026-09-25"]


def test_failures_leave_assistance_out_unless_asked():
    years = {"start_year": 2008, "end_year": 2008}
    assert run("fdic_get_failures", **years).total == 0
    result = run("fdic_get_failures", include_assistance=True, **years)
    assert result.banks[0].kind == "assistance"
    assert any("not failures" in w for w in result.warnings)


def test_old_failures_have_no_loss_and_no_buyer():
    result = run("fdic_get_failures", start_year=1934, end_year=1934)
    assert result.years[0].estimated_loss is None
    bank = result.banks[0]
    assert (bank.acquirer, bank.cert, bank.loss_as_of) == (None, None, None)


def test_a_year_with_a_missing_figure_has_no_total(monkeypatch):
    rows = [
        row | {"QBFASSET": None} if row["CERT"] == 24735 else row for row in FAILURES
    ]
    monkeypatch.setattr(fdic_api, "FAILURES", rows)
    year = run("fdic_get_failures", start_year=2023, end_year=2023).years[0]
    # Signature Bank's assets alone would be half of the year's.
    assert (year.count, year.assets, year.deposits) == (2, None, 263990911)


def test_failures_of_one_name_and_day_keep_one_order():
    result = run("fdic_get_failures", start_year=2014, end_year=2014)
    assert [b.cert for b in result.banks] == [10450, 21793]


def test_failures_limit_caps_the_list_and_not_the_counts():
    result = run("fdic_get_failures", start_year=2023, limit=1)
    assert (result.total, len(result.banks)) == (4, 1)
    assert sum(y.count for y in result.years) == 4


def test_local_deposits():
    result = run("fdic_get_local_deposits", state="VA", county="Fairfax County")
    assert (result.area, result.date) == ("Fairfax, Virginia", "2026-06-30")
    assert (result.institutions, result.branches, result.deposits) == (3, 4, 500)
    assert [(b.cert, b.branches, b.share) for b in result.banks] == [
        (628, 2, 70),
        (3511, 1, 30),
        (35, 1, 0),
    ]
    city = run("fdic_get_local_deposits", state="VA", county="Fairfax City")
    assert city.deposits == 500
    assert run("fdic_get_local_deposits", state="Virginia").deposits == 1000


def test_unknown_county_names_the_closest():
    with pytest.raises(NotFound, match="Fairfax"):
        run("fdic_get_local_deposits", state="VA", county="Farfax")
    with pytest.raises(NotFound, match="September"):
        run("fdic_get_local_deposits", state="VA", year=2025)


def test_connecticut_has_planning_regions_since_2023(calls):
    for county in ("Fairfield", "Fairfield County"):
        arguments = {"state": "CT", "county": county}
        with pytest.raises(NotFound, match="planning region since 2023"):
            run("fdic_get_local_deposits", **arguments)
        with pytest.raises(NotFound, match="planning region since 2023"):
            reproduce_code("fdic_get_local_deposits", arguments)
    assert not calls
    result = run("fdic_get_local_deposits", state="CT", county="Capitol")
    assert result.deposits == 100
    assert any("other borders" in w for w in result.warnings)
    # The counties are there for the years that have them.
    with pytest.raises(NotFound, match="no deposits"):
        run("fdic_get_local_deposits", state="CT", county="Fairfield", year=2022)


def test_newest_deposits_year():
    assert newest_deposits_year(date(2026, 9, 30)) == 2025
    assert newest_deposits_year(date(2026, 10, 1)) == 2026


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("fdic_get_bank_financials", {"certs": []}),
        ("fdic_get_bank_financials", {"certs": [0]}),
        ("fdic_get_bank_financials", {"certs": list(range(1, 12))}),
        ("fdic_get_bank_financials", {"certs": [628], "start": "2026"}),
        ("fdic_get_industry", {"start": "2026-Q3", "end": "2026-Q1"}),
        ("fdic_get_industry", {"frequency": "year", "start": "2026-Q1"}),
        ("fdic_get_industry", {"state": "Ontario"}),
        ("fdic_get_failures", {"start_year": 1900}),
        ("fdic_get_failures", {"start_year": 2024, "end_year": 2023}),
        ("fdic_get_local_deposits", {"state": "TX", "year": 1980}),
    ],
)
def test_bad_arguments(tool, arguments, calls):
    with pytest.raises(InvalidInput):
        run(tool, **arguments)
    with pytest.raises(InvalidInput):
        reproduce_code(tool, arguments)
    assert not calls


def test_a_cut_reply_is_an_error(monkeypatch):
    async def get(url, params):
        reply = answer(url.removeprefix(BASE), params)
        return reply | {"data": reply["data"][:1]}

    monkeypatch.setattr(client, "get_json", get)
    with pytest.raises(UpstreamError, match="but sent 1"):
        run("fdic_get_failures", start_year=2023)
    with pytest.raises(UpstreamError, match="but sent 4338"):
        run("fdic_get_industry")


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            reply = answer(url.path.lstrip("/"), dict(parse_qsl(url.query)))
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


def script_rows(result, url, folder):
    language = result.scripts[0].language
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    path = folder / "script"
    path.write_text(result.scripts[0].code.replace(BASE, url) + SAVE[language])
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=folder,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert (folder / f"data/raw/{result.tool}/fdic.json").exists()
    with open(folder / "out.csv") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments, rows_name",
    [
        ("fdic_get_bank_financials", {"certs": [628, 2208, 24735]}, "rows"),
        (
            "fdic_get_bank_financials",
            {"certs": [628], "start": "2026-Q2", "end": "2026-Q3"},
            "rows",
        ),
        ("fdic_get_industry", {}, "rows"),
        ("fdic_get_industry", {"state": "TX", "start": "2026-Q1"}, "rows"),
        ("fdic_get_industry", {"frequency": "year"}, "rows"),
        (
            "fdic_get_failures",
            {"start_year": 1934, "include_assistance": True},
            "banks",
        ),
        ("fdic_get_failures", {"state": "California"}, "banks"),
        ("fdic_get_local_deposits", {"state": "VA"}, "banks"),
        ("fdic_get_local_deposits", {"state": "VA", "county": "Fairfax City"}, "banks"),
    ],
)
def test_scripts_match_the_tools(
    tool, arguments, rows_name, language, server, tmp_path
):
    expected = [r.model_dump() for r in getattr(run(tool, **arguments), rows_name)]
    rows = script_rows(reproduce_code(tool, arguments, language), server, tmp_path)
    assert len(rows) == len(expected) > 0
    for row, tool_row in zip(rows, expected, strict=True):
        for name, text in row.items():
            value = tool_row[name]
            if value is None:
                assert text == "NA"
            elif isinstance(value, str):
                assert text == value
            else:
                # R writes 15 digits.
                assert float(text) == pytest.approx(value, rel=1e-14)
