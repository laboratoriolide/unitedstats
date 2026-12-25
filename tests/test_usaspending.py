"""Offline tests, against a stand-in for the USAspending API (usaspending_api.py)."""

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

import pytest
from usaspending_api import answer

from unitedstats.census.questions import PARTNERS
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.usaspending import client, places, tools
from unitedstats.usaspending.constants import API

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    cache.clear()
    made = []

    async def post(url, body, timeout):
        made.append(body)
        return answer(url.removeprefix(API), body)

    monkeypatch.setattr(client, "post_json", post)
    monkeypatch.setattr(client, "today", lambda: date(2026, 12, 24))
    return made


def run(tool, **arguments):
    return asyncio.run(getattr(tools, tool)(**arguments))


def awards(**arguments):
    return run("usaspending_get_awards", **arguments)


def rank(**arguments):
    return run("usaspending_rank_awards", **arguments)


def test_awards_in_a_country(calls):
    result = awards(country="Ecuador", start_year=2008, end_year=2020)
    assert (result.rows[0].period, result.rows[-1].period) == ("FY2020", "FY2008")
    assert result.rows[0].total == 142037984.1
    assert result.rows[0].direct_payments == 50615806.53
    assert result.rows[-1].contracts == 45690302.91
    assert "performed in Ecuador" in result.citation
    assert "FY2008 to FY2020" in result.citation
    assert calls[0]["filters"] == {
        "time_period": [{"start_date": "2007-10-01", "end_date": "2020-09-30"}],
        "place_of_performance_locations": [{"country": "ECU"}],
    }
    again = awards(country="ECU", start_year=2008, end_year=2020)
    assert again.provenance.cached and len(calls) == 1


def test_filters_reach_the_api(calls):
    awards(agency="nasa", state="tx", location="recipient", start_year=2025)
    assert calls[0]["filters"] == {
        "time_period": [{"start_date": "2024-10-01", "end_date": "2026-12-24"}],
        "agencies": [
            {
                "type": "awarding",
                "tier": "toptier",
                "name": "National Aeronautics and Space Administration",
            }
        ],
        "recipient_locations": [{"country": "USA", "state": "TX"}],
    }


def test_months_and_quarters_are_named_by_the_calendar():
    result = awards(
        country="Ecuador", location="recipient", frequency="month", start_year=2027
    )
    assert [(r.period, r.complete) for r in result.rows] == [
        ("2026-12", False),
        ("2026-11", True),
        ("2026-10", True),
    ]
    assert any("2026-12 is not over" in w for w in result.warnings)
    result = awards(country="Ecuador", frequency="quarter", start_year=2027)
    assert [(r.period, r.complete) for r in result.rows] == [("FY2027 Q1", False)]


@pytest.mark.parametrize(
    "time, label, after",
    [
        ({"fiscal_year": "2026", "month": "3"}, "2025-12", date(2026, 1, 1)),
        ({"fiscal_year": "2026", "month": "4"}, "2026-01", date(2026, 2, 1)),
        ({"fiscal_year": "2026", "month": "12"}, "2026-09", date(2026, 10, 1)),
        ({"fiscal_year": "2026", "quarter": "1"}, "FY2026 Q1", date(2026, 1, 1)),
        ({"fiscal_year": "2026", "quarter": "4"}, "FY2026 Q4", date(2026, 10, 1)),
        ({"fiscal_year": "2026"}, "FY2026", date(2026, 10, 1)),
    ],
)
def test_periods(time, label, after):
    assert client._period(time) == (label, after)


def warned(result, text):
    return any(text in warning for warning in result.warnings)


def test_warnings_fit_the_question():
    old = awards(start_year=2012, end_year=2012)
    assert warned(old, "flood insurance") and warned(old, "not outlays")
    assert not warned(old, "90 days") and not warned(old, "Places are")
    assert not warned(awards(agency="NASA", start_year=2012), "flood insurance")
    assert not warned(
        rank(by="country", fiscal_year=2012, award_type="grants"), "flood"
    )
    assert warned(rank(by="state", fiscal_year=2026), "90 days")
    assert not warned(rank(by="state", fiscal_year=2025), "90 days")
    assert not warned(awards(agency="NASA"), "90 days")


def test_medicare_is_flagged_wherever_a_state_has_direct_payments():
    flagged = [
        awards(state="Minnesota"),
        rank(by="agency", state="Minnesota"),
        rank(by="agency", state="Minnesota", award_type="direct_payments"),
        rank(by="state"),
    ]
    assert all(warned(result, "Medicare") for result in flagged)
    others = [
        awards(country="Ecuador"),
        rank(by="agency", country="Ecuador"),
        rank(by="agency", state="Minnesota", award_type="contracts"),
        rank(by="state", award_type="grants"),
    ]
    assert not any(warned(result, "Medicare") for result in others)


@pytest.mark.parametrize(
    "award_type, codes",
    # The groups of api.usaspending.gov/api/v2/references/award_types/, where 06 and
    # F006 are "Direct Payment for Specified Use", 10 and F007 "Direct Payment with
    # Unrestricted Use", 07 and F003 "Direct Loan", 08 and F004 guaranteed loans.
    [
        ("direct_payments", {"06", "10", "F006", "F007"}),
        ("loans", {"07", "08", "F003", "F004"}),
        ("grants", {"02", "03", "04", "05", "F001", "F002"}),
        ("contracts", {"A", "B", "C", "D"}),
        ("other", {"09", "11", "-1", "F005", "F008", "F009", "F010"}),
    ],
)
def test_each_award_type_asks_for_its_own_codes(calls, award_type, codes):
    rank(by="state", award_type=award_type)
    assert set(calls[0]["filters"]["award_type_codes"]) == codes


def test_a_ranking_of_loans_says_what_it_measures():
    assert warned(rank(by="state", award_type="loans"), "not the amount lent")
    assert not warned(rank(by="state"), "not the amount lent")


def test_rank_agencies_in_a_country(calls):
    result = rank(by="agency", country="Ecuador", limit=2)
    assert [(r.rank, r.code, r.amount) for r in result.rows] == [
        (1, "SSA", 48816222.0),
        (2, "USAID", 33365141.4),
    ]
    assert (result.fiscal_year, result.count) == (2026, 4)
    assert result.total == pytest.approx(105644300.4)
    assert "fiscal year 2026" in result.citation


def test_rank_countries_sorts_and_reports_what_has_no_country(calls):
    result = rank(by="country", location="recipient", award_type="grants")
    assert [r.code for r in result.rows] == ["USA", "JPN", "ECU", "MOZ"]
    assert warned(result, "-1,430,394 dollars with no country")
    assert calls[0]["scope"] == "recipient_location"
    assert "F001" in calls[0]["filters"]["award_type_codes"]


@pytest.mark.parametrize(
    "tool, arguments, message",
    [
        ("usaspending_get_awards", {"country": "Atlantis"}, "no country called"),
        ("usaspending_get_awards", {"country": "Korea"}, "Korea, South"),
        ("usaspending_get_awards", {"agency": "Homeland"}, "DHS"),
        ("usaspending_get_awards", {"agency": "NIH"}, "part of .* agency='HHS'"),
        ("usaspending_get_awards", {"agency": "Medicare"}, "part of .* agency='HHS'"),
        (
            "usaspending_rank_awards",
            {"by": "state", "agency": "the National Institutes of Health"},
            "part of .* agency='HHS'",
        ),
        ("usaspending_get_awards", {"state": "TX", "country": "ECU"}, "not both"),
        ("usaspending_get_awards", {"start_year": 2007}, "Use 2008 to 2027"),
        ("usaspending_get_awards", {"end_year": 2028}, "Use 2008 to 2027"),
        ("usaspending_get_awards", {"start_year": 2020, "end_year": 2019}, "after"),
        ("usaspending_rank_awards", {"by": "agency", "agency": "NASA"}, "Leave out"),
        ("usaspending_rank_awards", {"by": "state", "country": "ECU"}, "Leave out"),
        ("usaspending_rank_awards", {"by": "state", "limit": 0}, "limit"),
    ],
)
def test_bad_input_never_reaches_the_api(tool, arguments, message, calls):
    with pytest.raises(InvalidInput, match=message):
        run(tool, **arguments)
    with pytest.raises(InvalidInput, match=message):
        reproduce_code(tool, arguments)
    assert not calls


@pytest.mark.parametrize(
    "written, code",
    [
        ("South Korea", "KOR"),
        ("the bahamas", "BHS"),
        ("Czechia", "CZE"),
        ("Micronesia, Federated States of", "FSM"),
        ("Democratic Republic of Congo", "COD"),
    ],
)
def test_country_names(written, code):
    assert places.country(written).code == code


def test_every_country_the_planner_knows_is_in_the_list():
    for name in PARTNERS:
        if name != "European Union":
            assert places.country(name)


def test_every_name_in_the_lists_finds_itself():
    for find, table in (
        (places.agency, places.AGENCIES),
        (places.state, places.STATES),
        (places.country, places.COUNTRIES),
    ):
        assert all(find(row.name) == find(row.code) == row for row in table.values())


def test_agencies_in_a_question():
    assert places.agencies_in("What does the State Department spend?") == ["DOS"]
    assert places.agencies_in("NASA and the Pentagon") == ["DOD", "NASA"]
    assert places.agencies_in("Which states are paid the most?") == []
    # A part of a department is not the department.
    assert places.agencies_in("What do NIH and Medicare spend?") == []


@pytest.mark.parametrize(
    "reply",
    [
        {"detail": "no"},
        {"results": [{"time_period": {"fiscal_year": "2025"}}]},
        {"results": [], "page_metadata": {"hasNext": True}},
    ],
)
def test_an_unexpected_reply_is_an_error(reply, monkeypatch):
    async def post(url, body, timeout):
        return reply

    monkeypatch.setattr(client, "post_json", post)
    with pytest.raises(UpstreamError):
        awards()


def test_no_awards(monkeypatch):
    async def post(url, body, timeout):
        return {"results": []}

    monkeypatch.setattr(client, "post_json", post)
    with pytest.raises(NotFound):
        rank(by="agency", country="Tokelau")


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(answer(self.path.lstrip("/"), body)).encode())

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
    path.write_text(result.scripts[0].code.replace(API, url) + SAVE[language])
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
    assert (folder / f"data/raw/{result.tool}/usaspending.json").exists()
    with open(folder / "out.csv") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("usaspending_get_awards", {"country": "Ecuador", "start_year": 2008}),
        ("usaspending_get_awards", {"frequency": "month", "start_year": 2027}),
        ("usaspending_get_awards", {"frequency": "quarter", "start_year": 2027}),
        ("usaspending_rank_awards", {"by": "agency", "country": "Cote d'Ivoire"}),
        ("usaspending_rank_awards", {"by": "country", "limit": 3}),
    ],
)
def test_scripts_match_the_tools(tool, arguments, language, server, tmp_path):
    expected = [r.model_dump() for r in run(tool, **arguments).rows]
    rows = script_rows(reproduce_code(tool, arguments, language), server, tmp_path)
    assert len(rows) == len(expected) > 0
    for row, tool_row in zip(rows, expected, strict=True):
        for name, text in row.items():
            value = tool_row[name]
            if isinstance(value, str):
                assert text == value
            else:
                # R writes 15 digits.
                assert float(text) == pytest.approx(value, rel=1e-14)


def test_a_type_warns_that_the_two_tools_sort_awards_differently():
    def warnings(award_type):
        return client.rank_warnings(
            "agency", 2025, None, None, None, "recipient", award_type
        )

    assert client.TWO_SORTINGS in warnings("loans")
    assert client.TWO_SORTINGS not in warnings(None)
