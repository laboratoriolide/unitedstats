"""Offline tests, against a stand-in for Treasury's API (treasury_api.py)."""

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
from treasury_api import answer

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.treasury import client, tools
from unitedstats.treasury.constants import BASE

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
    return made


def run(tool, **arguments):
    return asyncio.run(getattr(tools, tool)(**arguments))


def test_debt_by_day(calls):
    result = run("treasury_get_debt")
    newest = result.rows[0]
    assert (newest.period, newest.total) == ("2005-04-05", 7782816546352.29)
    assert newest.held_by_public == 4598953967857.68
    assert "Debt to the Penny" in result.citation and "2005-04-05" in result.citation
    assert run("treasury_get_debt").provenance.cached and len(calls) == 1


def test_missing_split_is_null_whether_treasury_writes_zero_or_null():
    rows = run("treasury_get_debt", start="2005-03-29", end="2005-03-30").rows
    assert [(r.held_by_public, r.intragovernmental) for r in rows] == [(None, None)] * 2


def test_month_end_leaves_out_a_month_that_may_not_be_over():
    rows = run("treasury_get_debt", frequency="month_end").rows
    assert [(r.period, r.date) for r in rows] == [("2005-03", "2005-03-31")]
    # The days after March show that it is over.
    rows = run("treasury_get_debt", frequency="month_end", end="2005-03").rows
    assert [r.date for r in rows] == ["2005-03-31"]


def test_debt_by_fiscal_year_handles_the_old_dates():
    rows = run(
        "treasury_get_debt", frequency="fiscal_year", start="1841", end="1843"
    ).rows
    assert [(r.period, r.date) for r in rows] == [
        ("FY1843", "1843-07-01"),
        ("FY1842", "1843-01-01"),
        ("FY1841", "1842-01-01"),
    ]


def test_budget_uses_the_newest_statement():
    result = run("treasury_get_budget")
    current, last = result.rows
    assert (current.period, current.months) == ("FY2027", 2)
    assert (last.period, last.months) == ("FY2026", 12)
    assert (last.deficit, last.statement) == (1988325772072.35, "2026-11")
    assert any("FY2027 is not over" in w for w in result.warnings)


def test_budget_as_an_older_statement_printed_it():
    rows = run("treasury_get_budget", start="2026", end="2026", statement="2026-10")
    assert rows.rows[0].deficit == 1992568965685.35
    with pytest.raises(NotFound, match="no statement for 2026-12"):
        run("treasury_get_budget", statement="2026-12")


def test_budget_by_month_puts_autumn_in_the_right_year():
    rows = run("treasury_get_budget", frequency="month").rows
    assert [r.period for r in rows] == ["2026-11", "2026-10", "2026-09", "2025-10"]
    assert rows[2].outlays == 580628560692.96


def test_breakdown():
    rows = run("treasury_get_budget_breakdown").rows
    assert {r.month for r in rows} == {"2026-11"}
    assert [(r.side, r.category) for r in rows if r.category == "Total"] == [
        ("receipts", "Total"),
        ("outlays", "Total"),
    ]
    result = run(
        "treasury_get_budget_breakdown",
        months=["2015-03", "2026-11", "2026-12"],
        categories=["net interest"],
    )
    assert [r.fiscal_year_to_date for r in result.rows] == [
        210198965803.14,
        106829193889.51,
    ]
    assert "No statement for 2026-12." in result.warnings
    with pytest.raises(InvalidInput, match="Customs Duties"):
        run("treasury_get_budget_breakdown", categories=["tariffs"])
    with pytest.raises(NotFound):
        run("treasury_get_budget_breakdown", months=["2010-01"])


def test_interest_rates():
    rows = run("treasury_get_interest_rates").rows
    assert (rows[0].month, rows[0].rate, len(rows)) == ("2026-11", 4.101, 3)
    rows = run("treasury_get_interest_rates", start="2026-10", security="bills").rows
    assert [r.rate for r in rows] == [4.101, 4.014]
    with pytest.raises(NotFound, match="Treasury Notes"):
        run("treasury_get_interest_rates", security="gold")
    with pytest.raises(NotFound, match="2001-01"):
        run("treasury_get_interest_rates", end="1999-01")


def test_interest_expense():
    result = run("treasury_get_interest_expense")
    assert [(r.period, r.months) for r in result.rows] == [
        ("FY2027", 2),
        ("FY2026", 12),
    ]
    assert result.rows[1].total == 700000000000.40
    assert result.rows[0].government_accounts == 23751422076.25
    month = run("treasury_get_interest_expense", frequency="month", start="2026-11")
    assert [r.total for r in month.rows] == [58952037752.23]


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("treasury_get_debt", {"start": "2026-11"}),
        ("treasury_get_debt", {"start": "2026-02-30"}),
        ("treasury_get_debt", {"frequency": "month_end", "start": "2026-13"}),
        ("treasury_get_budget", {"start": "FY2026"}),
        ("treasury_get_budget", {"start": "2026", "end": "2025"}),
        ("treasury_get_budget_breakdown", {"months": []}),
        ("treasury_get_interest_rates", {"start": "2026-01,record_date:gte:x"}),
    ],
)
def test_bad_periods(tool, arguments, calls):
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
        run("treasury_get_budget")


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
    assert (folder / f"data/raw/{result.tool}/treasury.json").exists()
    with open(folder / "out.csv") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("treasury_get_debt", {}),
        ("treasury_get_debt", {"frequency": "month_end", "end": "2005-03"}),
        ("treasury_get_debt", {"frequency": "fiscal_year", "end": "2025"}),
        ("treasury_get_budget", {}),
        ("treasury_get_budget", {"frequency": "month", "statement": "2026-10"}),
        ("treasury_get_budget_breakdown", {}),
        (
            "treasury_get_budget_breakdown",
            {"months": ["2015-03", "2026-11"], "categories": ["Net interest"]},
        ),
        ("treasury_get_interest_rates", {}),
        ("treasury_get_interest_rates", {"start": "2026-10", "security": "Bills"}),
        ("treasury_get_interest_expense", {}),
        ("treasury_get_interest_expense", {"frequency": "month", "end": "2026-10"}),
    ],
)
def test_scripts_match_the_tools(tool, arguments, language, server, tmp_path):
    expected = [r.model_dump() for r in run(tool, **arguments).rows]
    rows = script_rows(reproduce_code(tool, arguments, language), server, tmp_path)
    assert len(rows) == len(expected) > 0
    for row, tool_row in zip(rows, expected, strict=True):
        for name, text in row.items():
            value = tool_row[name]
            if name == "period":
                value = value.removeprefix("FY")
            if value is None:
                assert text == "NA"
            elif isinstance(value, str):
                assert text == value
            else:
                # R writes 15 digits.
                assert float(text) == pytest.approx(value, rel=1e-14)
