"""The tools and the scripts, against a stand-in for data.cdc.gov."""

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
from cdc_api import DATA, LATE, answer
from fastmcp import Client

from unitedstats.cdc import client, tools
from unitedstats.cdc.constants import BASE, EARLY, STATES
from unitedstats.cdc.life_tables import NATION_REPORTS, NATION_YEARS, STATE_YEARS
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.server import mcp

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    made = []

    async def get(url, params):
        made.append(url)
        return answer(url.removeprefix(BASE).removesuffix(".json"), params)

    monkeypatch.setattr(client, "get_json", get)
    cache.clear()
    yield made
    cache.clear()


def run(tool, **arguments):
    return asyncio.run(getattr(tools, tool)(**arguments))


def test_birth_rates():
    result = run("cdc_get_birth_rates")
    assert [(r.month, r.indicator, r.rate) for r in result.rows] == [
        ("2025-12", "15-44 years", 53.2)
    ]
    assert result.provisional and "Provisional" in result.warnings[0]
    assert "data.cdc.gov/d/uy5v-d493" in result.citation
    assert "2025-12" in result.citation
    assert "does not imply endorsement" in result.provenance.notice


def test_one_month_and_twelve_months_are_told_apart():
    year = run("cdc_get_death_rates", start="2025-12", end="2025-12")
    month = run("cdc_get_death_rates", span="1-month", start="2025-12", end="2025-12")
    assert (year.rows[0].rate, month.rows[0].rate) == (689.7, 724.3)
    assert any("multiplied by 12" in w for w in month.warnings)


def test_a_rate_that_is_not_ready_is_null_with_the_reason():
    row = run("cdc_get_death_rates", causes=["Drug overdose"]).rows[0]
    assert (row.month, row.rate, row.flag) == ("2026-08", None, LATE)


def test_infant_and_maternal_mortality():
    infant = run("cdc_get_infant_maternal_mortality")
    assert {r.indicator: r.rate for r in infant.rows}["Infant mortality"] == 5.38
    assert infant.units == "per 100,000 live births; per 1,000 live births"
    maternal = run("cdc_get_infant_maternal_mortality", kind="maternal")
    assert maternal.rows[0].rate == 16.4
    # Every maternal rate is per 100,000.
    assert any("units differ" in w for w in infant.warnings)
    assert not any("units differ" in w for w in maternal.warnings)


def test_counts_by_state():
    result = run("cdc_get_birth_death_counts", states=["texas"])
    assert [(r.month, r.state, r.count) for r in result.rows] == [
        ("2024-06", "Texas", 30467),
        ("2024-05", "Texas", 31507),
        ("2023-08", "Texas", 35428),
    ]
    assert any("newest month in this dataset is 2024-06" in w for w in result.warnings)


def test_new_york_births_leave_out_the_city():
    def warned(measure):
        result = run("cdc_get_birth_death_counts", measure=measure, states=["New York"])
        return any("leave out New York City" in w for w in result.warnings)

    assert warned("births") and not warned("deaths")


def test_a_calendar_year_of_births():
    result = run(
        "cdc_get_birth_death_counts", span="12-month", start="2023-12", end="2023-12"
    )
    assert result.rows[0].count == 3_594_000
    assert any("nearest thousand" in w for w in result.warnings)


@pytest.mark.parametrize(
    "arguments", [{"span": "12-month"}, {"measure": "infant deaths"}]
)
def test_counts_cdc_has_for_the_nation_only(arguments, calls):
    with pytest.raises(InvalidInput, match="United States only"):
        run("cdc_get_birth_death_counts", states=["Texas"], **arguments)
    assert not calls


def test_a_month_that_is_not_over_says_so():
    result = run("cdc_get_deaths")
    assert [r.period for r in result.rows] == ["2026-12", "2026-11", "2026-09"]
    assert [w for w in result.warnings if "not over" in w] == [
        "2026-12 is not over: it is counted through 2026-12-12."
    ]
    assert any("received by 2026-12-17" in w for w in result.warnings)


def test_new_york_comes_with_its_city():
    result = run("cdc_get_deaths", states=["New York"], frequency="year")
    assert {r.state: r.deaths for r in result.rows} == {
        "New York": 104028,
        "New York City": 55360,
    }
    assert any("Add the two" in w for w in result.warnings)
    assert not any("not over" in w for w in result.warnings)


def test_a_held_back_count_is_null_not_zero():
    result = run("cdc_get_deaths", states=["Alaska"], frequency="year")
    assert result.rows[0].influenza is None


def test_state_rates_use_the_newest_quarter_of_each_cause():
    result = run(
        "cdc_get_state_death_rates",
        states=["District of Columbia", "United States"],
        causes=["Heart disease", "Suicide"],
    )
    assert [(r.quarter, r.cause, r.state, r.rate) for r in result.rows] == [
        ("2025-Q3", "Heart disease", "District of Columbia", 161.5),
        ("2025-Q3", "Heart disease", "United States", 157),
        ("2025-Q2", "Suicide", "District of Columbia", None),
        ("2025-Q2", "Suicide", "United States", 13.7),
    ]
    assert any("archived" in w for w in result.warnings)


def test_every_state_has_a_row():
    rows = run("cdc_get_state_death_rates", causes=["Heart disease"]).rows
    assert len(rows) == 52


def test_leading_causes_are_final_and_ranked():
    result = run("cdc_get_leading_causes")
    assert [r.cause for r in result.rows] == [
        "All causes",
        "Cancer",
        "Alzheimer's disease",
    ]
    assert not result.provisional
    assert any("ends in 2017" in w for w in result.warnings)


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("cdc_get_birth_rates", {"start": "2026"}),
        ("cdc_get_birth_rates", {"topics": []}),
        ("cdc_get_death_rates", {"start": "2026-13"}),
        ("cdc_get_death_rates", {"start": "2026-02", "end": "2026-01"}),
        ("cdc_get_deaths", {"states": ["Tejas"]}),
        ("cdc_get_deaths", {"states": []}),
        ("cdc_get_birth_death_counts", {"states": ["New York City"]}),
        ("cdc_get_state_death_rates", {"start": "2025 Q3"}),
        ("cdc_get_leading_causes", {"start": "2017' OR 1=1"}),
    ],
)
def test_bad_input_reaches_no_one(tool, arguments, calls):
    with pytest.raises(InvalidInput):
        run(tool, **arguments)
    with pytest.raises(InvalidInput):
        reproduce_code(tool, arguments)
    assert not calls


def test_unknown_causes_are_refused():
    async def call():
        async with Client(mcp) as session:
            return await session.call_tool(
                "call_tool",
                {"name": "cdc_get_death_rates", "arguments": {"causes": ["Boredom"]}},
                raise_on_error=False,
            )

    assert asyncio.run(call()).is_error
    with pytest.raises(InvalidInput):
        reproduce_code("cdc_get_death_rates", {"causes": ["Boredom"]})


def test_a_period_out_of_range_says_what_there_is():
    with pytest.raises(NotFound, match="covers 2023-08 to 2024-06"):
        run("cdc_get_birth_death_counts", states=["Texas"], start="2025-01")


def test_a_filter_cdc_ignored_is_an_error(monkeypatch):
    async def get(url, params):
        return DATA[EARLY.code]

    monkeypatch.setattr(client, "get_json", get)
    with pytest.raises(UpstreamError, match="than asked for"):
        run("cdc_get_death_rates")


def test_replies_are_cached(calls):
    assert not run("cdc_get_deaths").provenance.cached
    assert run("cdc_get_deaths").provenance.cached
    assert len(calls) == 1


def test_life_expectancy_joins_the_download_and_the_copies():
    result = run("cdc_get_life_expectancy", sexes=["Both sexes"], start="1900")
    figures = {r.year: r.life_expectancy for r in result.rows}
    assert (figures["1900"], figures["2017"]) == (47.3, 78.6)
    assert (figures["2018"], figures["2025"]) == (78.7, 79.3)
    # 2018 is in both, and comes once.
    assert len(result.rows) == len(figures)
    assert not result.provisional
    assert "w9j2-ggv5" in result.citation and "db581.pdf" in result.citation
    assert any("Before 1929" in w for w in result.warnings)


def test_recent_life_expectancy_needs_no_download(calls):
    result = run("cdc_get_life_expectancy", start="2025")
    assert [(r.sex, r.life_expectancy) for r in result.rows] == [
        ("Both sexes", 79.3),
        ("Female", 81.8),
        ("Male", 76.8),
    ]
    assert not calls
    assert "copied" in " ".join(result.warnings)


def test_states_are_ranked_by_life_expectancy():
    rows = run("cdc_get_state_life_expectancy").rows
    assert len(rows) == 52 and {r.year for r in rows} == {"2024"}
    assert (rows[0].state, rows[0].life_expectancy) == ("New Jersey", 81.2)
    assert (rows[-1].state, rows[-1].standard_error) == ("Mississippi", 0.092)


def test_life_expectancy_of_a_state_over_time():
    result = run("cdc_get_state_life_expectancy", states=["texas"], start="2018")
    figures = [(r.year, r.life_expectancy) for r in result.rows]
    assert figures == [
        ("2024", 78.6),
        ("2023", 78.1),
        ("2022", 77.1),
        ("2021", 75.4),
        ("2020", 76.5),
        ("2019", 78.6),
        ("2018", 78.5),
    ]
    assert any("standard errors" in w for w in result.warnings)


def test_a_state_missing_from_a_download_is_an_error():
    with pytest.raises(UpstreamError, match="1 rows for 2019 instead of 2"):
        run(
            "cdc_get_state_life_expectancy",
            states=["Texas", "Ohio"],
            start="2019",
            end="2019",
        )


def test_years_without_life_expectancy():
    with pytest.raises(NotFound, match="2018 to 2024"):
        run("cdc_get_state_life_expectancy", start="2025")
    with pytest.raises(NotFound, match="1900 to 2025"):
        run("cdc_get_life_expectancy", end="1899")


def test_the_copied_tables_are_whole():
    for year, table in STATE_YEARS.items():
        assert set(table) == set(STATES), year
        # Printed from the highest to the lowest.
        totals = [figures[0] for figures in table.values()]
        assert totals == sorted(totals, reverse=True), year
        for both, _, male, _, female, _ in table.values():
            assert male < both < female
    assert set(NATION_YEARS) == set(NATION_REPORTS)


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            code = url.path.strip("/").removesuffix(".json")
            reply = answer(code, dict(parse_qsl(url.query)))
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
    # Life expectancy has a file for each dataset, or none.
    if "life_expectancy" not in result.tool:
        assert (folder / f"data/raw/{result.tool}/cdc.json").exists()
    with open(folder / "out.csv") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("cdc_get_birth_rates", {"topics": ["Teen Birth Rates"]}),
        ("cdc_get_death_rates", {"causes": ["All causes", "Drug overdose"]}),
        ("cdc_get_infant_maternal_mortality", {}),
        ("cdc_get_birth_death_counts", {"states": ["Texas"], "start": "2024-01"}),
        ("cdc_get_deaths", {}),
        ("cdc_get_deaths", {"states": ["Alaska", "New York"], "frequency": "year"}),
        (
            "cdc_get_state_death_rates",
            {
                "states": ["United States", "Alaska", "District of Columbia"],
                "causes": ["Suicide", "Heart disease"],
            },
        ),
        ("cdc_get_leading_causes", {}),
        ("cdc_get_leading_causes", {"causes": ["Alzheimer's disease"], "end": "2017"}),
        ("cdc_get_life_expectancy", {"start": "1900"}),
        ("cdc_get_life_expectancy", {"sexes": ["Male"], "start": "2024"}),
        ("cdc_get_state_life_expectancy", {}),
        (
            "cdc_get_state_life_expectancy",
            {
                "states": ["Texas", "United States"],
                "sexes": ["Both sexes", "Female"],
                "start": "2018",
            },
        ),
    ],
)
def test_scripts_match_the_tools(tool, arguments, language, server, tmp_path):
    expected = [r.model_dump() for r in run(tool, **arguments).rows]
    rows = script_rows(reproduce_code(tool, arguments, language), server, tmp_path)
    assert len(rows) == len(expected) > 0
    for row, tool_row in zip(rows, expected, strict=True):
        assert list(row) == list(tool_row)
        for name, text in row.items():
            value = tool_row[name]
            if value is None:
                assert text == "NA"
            elif isinstance(value, str):
                same = text.title() if tool == "cdc_get_birth_death_counts" else text
                assert same == value
            else:
                assert float(text) == pytest.approx(value, rel=1e-14)
