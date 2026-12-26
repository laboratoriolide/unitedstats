"""Offline tests of home loans, from the HMDA Data Browser API."""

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
from urllib.parse import urlsplit

import pytest
from hmda_api import READ_ON, Api, reply

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import USER_AGENT
from unitedstats.hmda import client
from unitedstats.hmda.client import get_home_loans
from unitedstats.hmda.constants import GROUPS
from unitedstats.planner.tools import plan_query
from unitedstats.reproduce.tools import reproduce_code


@pytest.fixture(autouse=True)
def api(monkeypatch):
    found = Api()
    monkeypatch.setattr(client, "get_json", found.get)
    monkeypatch.setattr(client, "today", lambda: READ_ON.date())
    return found


def run(coroutine):
    return asyncio.run(coroutine)


def get(places=None, by=None, start=None, end=None):
    return run(get_home_loans(places, by, start, end))


def says(result, text):
    return any(text in warning for warning in result.warnings)


def test_the_nation_in_the_newest_year():
    result = get()
    row = result.rows[0].model_dump()
    assert row.pop("denial_rate") == pytest.approx(
        100 * 2_115_090 / (6_827_891 + 417_961 + 2_115_090)
    )
    assert row == {
        "place": "United States",
        "year": 2025,
        "group": None,
        "applications": 11_766_671,
        "originated": 6_827_891,
        "originated_amount": 2_407_172_115_000,
        "approved_not_accepted": 417_961,
        "denied": 2_115_090,
        "withdrawn": 1_710_723,
        "incomplete": 695_006,
    }
    assert says(result, "leaves out withdrawn and incomplete")
    assert says(result, "Not final yet: 2025.")
    assert not says(result, "Not every lender reports")
    assert "applications of 2025, retrieved" in result.citation
    assert result.provenance.url == (
        "https://ffiec.cfpb.gov/v2/data-browser-api/view/nationwide/aggregations"
        "?years=2025&actions_taken=1,2,3,4,5"
    )


def test_one_request_per_year_because_the_api_ignores_the_others(api):
    result = get(None, None, 2022, 2025)
    assert [row.year for row in result.rows] == [2025, 2024, 2023, 2022]
    assert sorted(year for _, year, _ in api.asked) == [2022, 2023, 2024, 2025]
    assert says(result, "back to 25 for 2023")
    assert says(result, "Not final yet: 2023, 2024, 2025.")


def test_places_by_name_and_code():
    result = get(["tx", "Harris County, Texas", "metro 26420"], None, 2024, 2024)
    assert [(row.place, row.originated) for row in result.rows] == [
        ("Texas", 494_656),
        ("Harris County, Texas", 58_870),
        ("Metro area 26420", 114_808),
    ]
    assert result.provenance.limits.startswith("One request per place and year: 3")
    again = get(["Texas", "48201"], None, 2024, 2024)
    assert [row.place for row in again.rows] == ["Texas", "Harris County, Texas"]
    assert again.provenance.cached


def test_groups_add_up_and_carry_the_warnings():
    total = get(["TX"], None, 2024, 2024).rows[0]
    result = get(["TX"], "race", 2024, 2024)
    assert [row.group for row in result.rows] == list(GROUPS["race"][1])
    for field in ("applications", "originated", "denied"):
        assert sum(getattr(r, field) for r in result.rows) == getattr(total, field)
    assert says(result, "do not account for income")
    assert says(result, "White includes Hispanic white")
    nation = {row.group: row for row in get(None, "race", 2024, 2024).rows}
    assert nation["Black or African American"].denial_rate == pytest.approx(
        36.7, abs=0.1
    )
    assert nation["White"].denial_rate == pytest.approx(21.8, abs=0.1)


def test_purposes_have_names():
    rows = {row.group: row for row in get(None, "loan_purpose", 2023, 2023).rows}
    refinanced = (
        rows["Refinancing without cash out"].originated
        + rows["Cash-out refinancing"].originated
    )
    # The CFPB's report says 1,084 thousand and 3,449 thousand.
    assert refinanced == 1_084_479
    assert rows["Home purchase"].originated == 3_452_630


def test_no_data_is_not_zero():
    # The API answers zeros for a county or metro area it does not have that year.
    result = get(["09001", "metro 31080", "TX"], None, 2024, 2024)
    assert [row.place for row in result.rows] == ["Texas"]
    assert says(result, "no data, not a zero")
    assert says(result, "31084") and says(result, "up to 2023")
    with pytest.raises(NotFound, match="no data, not a zero"):
        get(["Fairfield County, Connecticut"], None, 2024, 2024)
    # And HTTP 404 for a code it does not know.
    with pytest.raises(NotFound, match="Metro area 99999"):
        get(["metro 99999"])


def test_a_group_can_have_a_true_zero():
    result = get(["Loving County, Texas"], "race", 2024, 2024)
    assert len(result.rows) == 9
    empty = next(row for row in result.rows if row.group == "Asian")
    assert empty.applications == 0 and empty.denial_rate is None
    assert says(result, "fewer than 100 decisions")


def test_a_reply_with_a_missing_cell_is_an_error():
    broken = reply("nationwide", 2024)
    broken["aggregations"].pop()
    with pytest.raises(UpstreamError, match="left out"):
        client.parse(broken, None)
    with pytest.raises(UpstreamError, match="unexpected shape"):
        client.parse({"aggregations": [{"count": 1}]}, None)


def test_a_year_that_is_not_out(monkeypatch):
    monkeypatch.setattr(client, "today", lambda: date(2027, 3, 1))
    assert client.newest_year() == 2025
    with pytest.raises(NotFound, match="no figures for 2026 yet"):
        get(None, None, 2026, 2026)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ((None, None, 2017, 2020), "Years go from 2018 to 2025"),
        ((None, None, 2024, 2023), "the first one before the last"),
        ((["Houston"],), "fhfa_search_places"),
        ((["all states"], None, 2023, 2024), "too many"),
    ],
)
def test_bad_requests(arguments, message):
    with pytest.raises(InvalidInput, match=message):
        get(*arguments)


def test_an_unknown_county_gets_close_names():
    with pytest.raises(NotFound, match="Harris County"):
        get(["Haris, Texas"])


def cite(series_id, value, unit, period="2024"):
    return CitedFigure(
        source="hmda", series_id=series_id, period=period, value=value, unit=unit
    )


def test_check_answer_reads_the_figures_again():
    result = run(
        check_answer(
            "How many mortgages were denied in 2024?",
            [
                cite("denial_rate/United States", "24.3", "percent"),
                cite("denied/United States", "2.1", "million"),
                cite("originated_amount/Texas", "173", "billion dollars"),
                cite("denial_rate/race/Asian/Texas", "50", "percent"),
                cite("denials/Texas", "1", None),
                cite("denied/color/Asian/Texas", "1", None),
            ],
        )
    )
    assert result.confirmed == [0, 1, 2]
    assert {(p.figure, p.check) for p in result.problems} >= {(3, "value")}
    assert "withdrawn and incomplete" in result.model_dump_json()


def test_plan():
    plan = plan_query("How many mortgages were denied in Texas in 2024?")
    step = plan.topics[0].steps[0]
    assert step.tool == "hmda_get_home_loans"
    assert step.arguments == {
        "places": ["Texas"],
        "start_year": 2024,
        "end_year": 2024,
    }
    assert not plan.not_covered
    by_race = plan_query("Are Black applicants denied mortgages more often?").topics[0]
    assert by_race.steps[0].arguments == {"by": "race"}
    ranking = plan_query("Which state has the highest mortgage denial rate?").topics[0]
    assert ranking.steps[0].arguments == {"places": ["all states"]}
    city = plan_query("Mortgage lending in Houston since 2019").topics[0].steps
    assert [s.tool for s in city] == ["fhfa_search_places", "hmda_get_home_loans"]


@pytest.mark.parametrize(
    "question",
    [
        "What is the interest rate on a 30-year mortgage?",
        "How much did mortgage rates rise?",
        "What mortgage rate can I get?",
        "What interest rate do people get on a mortgage?",
        "How many mortgages were denied, and what is the mortgage rate?",
    ],
)
def test_mortgage_rates_are_still_not_covered(question):
    assert [g.label for g in plan_query(question).not_covered] == ["Mortgage rates"]


@pytest.fixture
def site():
    """Answers as the agency's site does: only to a client that says what it is."""
    replies = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            known = self.headers["User-Agent"] == USER_AGENT
            self.send_response(200 if known else 403)
            self.end_headers()
            if known:
                self.wfile.write(json.dumps(replies[self.path]).encode())

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}", replies
    http.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
def test_scripts_match_the_tool(tmp_path, site, language):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if runner is None:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    save = {
        "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
    }
    for places, by, year in (
        (["TX", "metro 31080", "Harris County, Texas"], None, 2024),
        (["Loving County, Texas", "US"], "race", 2024),
        (None, "loan_purpose", 2023),
    ):
        arguments = {"places": places, "by": by, "start_year": year, "end_year": year}
        code = (
            reproduce_code("hmda_get_home_loans", arguments, language).scripts[0].code
        )
        address, replies = site
        real = urlsplit(client.BASE)
        requests = client.resolve(places, by, year, year)
        for request in requests:
            kind = request.place.kind
            field = GROUPS[by][0] if by else ""
            place = f"{kind}={request.place.code}" if kind else "nationwide"
            url = urlsplit(request.url)
            replies[f"{url.path}?{url.query}"] = reply(place, year, field)
        path = tmp_path / "script"
        code = code.replace(
            f"{real.scheme}://{real.netloc}{real.path}", address + real.path
        )
        path.write_text(code + save[language], encoding="utf-8")
        shutil.rmtree(tmp_path / "data", ignore_errors=True)
        done = subprocess.run(
            [runner, str(path)],
            cwd=tmp_path,
            check=False,
            env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        assert done.returncode == 0, done.stderr
        raw = tmp_path / "data/raw/hmda_get_home_loans"
        assert len(list(raw.iterdir())) == len(requests)
        with open(tmp_path / "out.csv", encoding="utf-8") as file:
            theirs = {(r["place"], r["group"]): r for r in csv.DictReader(file)}
        ours = get(places, by, year, year).rows
        assert len(theirs) == len(ours)
        for row in ours:
            other = theirs[row.place, row.group or "All"]
            assert int(other["applications"]) == row.applications
            assert float(other["originated_amount"]) == row.originated_amount
            assert float(other["incomplete"]) == row.incomplete
            if row.denial_rate is None:
                assert other["denial_rate"] == "NA"
            else:
                assert float(other["denial_rate"]) == pytest.approx(row.denial_rate)
