"""The scripts are run for real, against a local server that answers like BLS."""

import csv
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from unitedstats.bls import constants
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.tools import (
    BUILDERS,
    reproduce_code,
    reproduce_code_tool,
)

IDS = ["LNS14000000", "CUSR0000SA0"]
SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture
def fake_bls():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(body)
            year = body["endyear"]
            rows = [
                {
                    "year": year,
                    "period": "M11",
                    "value": "4.0",
                    "footnotes": [{"code": "P", "text": "preliminary"}],
                },
                {"year": year, "period": "M10", "value": "-", "footnotes": [{}]},
            ]
            series = [{"seriesID": s, "data": rows} for s in body["seriesid"]]
            reply = json.dumps(
                {
                    "status": "REQUEST_SUCCEEDED",
                    "message": [],
                    "Results": {"series": series},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", received
    server.shutdown()


def run_script(result, language, url, folder):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        # CI sets REQUIRE_R, so a missing R cannot pass unnoticed there.
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = next(s.code for s in result.scripts if s.language == language)
    path = folder / "script"
    path.write_text(code.replace(constants.V1.url, url) + SAVE[language])
    command = [sys.executable if language == "python" else rscript, str(path)]
    env = {**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
    done = subprocess.run(
        command,
        check=False,
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(folder / "out.csv") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("language", ["python", "r"])
def test_series_script_runs(language, fake_bls, tmp_path):
    url, received = fake_bls
    # 12 years is more than v1 gives per call, so the script asks twice.
    arguments = {"series_ids": IDS, "start_year": 2015, "end_year": 2026}
    result = reproduce_code("bls_get_series", arguments, language)
    rows = run_script(result, language, url, tmp_path)
    assert [(b["startyear"], b["endyear"]) for b in received] == [
        ("2015", "2024"),
        ("2025", "2026"),
    ]
    assert received[0]["seriesid"] == IDS
    assert [r["series_id"] for r in rows] == sorted(IDS * 4)
    assert [(r["year"], r["period"], float(r["value"])) for r in rows[:1]] == [
        ("2026", "M11", 4.0)
    ]
    assert rows[0]["preliminary"].lower() == "true"
    assert (rows[1]["value"], rows[1]["preliminary"].lower()) == ("NA", "false")
    assert (tmp_path / "data/raw/bls_get_series/bls_2.json").exists()


@pytest.mark.parametrize("language", ["python", "r"])
def test_latest_script_keeps_one_row(language, fake_bls, tmp_path):
    url, received = fake_bls
    result = reproduce_code("bls_get_latest", {"series_ids": IDS[:1]}, language)
    rows = run_script(result, language, url, tmp_path)
    assert received[0]["seriesid"] == IDS[:1]
    assert [r["period"] for r in rows] == ["M11"]


def test_python_script_prints_where_windows_saves_output(
    fake_bls, tmp_path, monkeypatch
):
    # Windows gives a file or a pipe this encoding, which has no box characters.
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    monkeypatch.setenv("PYTHONUTF8", "0")
    url, _ = fake_bls
    result = reproduce_code("bls_get_latest", {"series_ids": IDS[:1]}, "python")
    assert run_script(result, "python", url, tmp_path)


REQUIRED = {
    "bls_get_series": {"series_ids": ["CES0000000001", "XYZ123"]},
    "bls_get_latest": {"series_ids": ["LNU04000000"]},
    "census_get_trade": {"partners": ["Ecuador"]},
    "census_get_acs": {"variables": ["B19013_001"], "years": [2023, 2024]},
    "census_get_indicators": {"indicators": ["MARTS/44X72/SM/US/SA"]},
    "census_get_population": {"years": [2020], "vintage": 2024},
    "census_get_small_areas": {"years": [2025]},
    "census_get_county_business": {"year": 2023},
    "cms_get_medicare_enrollment": {"start": "2026-07", "end": "2026-08"},
    "cms_get_medicaid_enrollment": {"start": "2026-07", "end": "2026-08"},
    "nyfed_get_rates": {"rates": ["SOFR", "SOFRINDEX"]},
    "usaspending_rank_awards": {"by": "state"},
    "bjs_get_victimization_by_group": {"by": "age"},
    "fhfa_get_house_prices": {"places": ["TX"]},
    "fdic_get_bank_financials": {"certs": [628]},
    "fdic_get_local_deposits": {"state": "TX"},
    "bts_get_transport": {"series": ["traffic_deaths"]},
    "ncua_get_credit_union_totals": {"places": ["TX"]},
    "frb_get_series": {"series_names": ["IP.B50001.S"]},
    "dhs_get_immigration": {"measure": "naturalizations"},
    "dhs_get_refugees_and_asylum": {"kind": "asylum"},
    "irs_get_state_income": {"years": [2023]},
    "irs_get_state_migration": {"years": [2024]},
    "irs_get_migration_flows": {"state": "TX", "years": [2024]},
    "ers_get_food_price_forecasts": {"item": "All food", "year": 2025},
    "ers_get_farm_finances": {"series_ids": ["FIANTFI--P"]},
    "nces_get_test_scores": {"subject": "reading", "grade": 4},
    "nces_compare_states": {"subject": "reading", "grade": 4},
    "noaa_get_climate": {"places": ["TX"]},
    "epa_get_air_quality": {"places": ["Houston, TX"]},
    "calc_real_values": {
        "source": "bls",
        "series_id": "CES0500000003",
        "periods": ["2025", "2026-11"],
    },
    "calc_per_person": {
        "source": "treasury",
        "series_id": "budget/deficit",
        "periods": ["FY2026"],
        "vintage": 2026,
    },
    "calc_acs_total": {
        "variables": ["B19001_002", "B19001_003"],
        "geographies": ["TX"],
        "year": 2024,
    },
}


def header(tool, language="python", **arguments):
    """The comments before the code, joined into one line."""
    code = reproduce_code(tool, arguments, language).scripts[0].code
    lines = code.partition("\n\n")[0].splitlines()
    assert all(line.startswith("#") for line in lines), lines
    return " ".join(" ".join(line.lstrip("# ") for line in lines).split())


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool", BUILDERS)
def test_every_script_says_its_packages_and_units(tool, language):
    arguments = REQUIRED.get(tool, {})
    text = header(tool, language, **arguments)
    script = reproduce_code(tool, arguments, language).scripts[0]
    assert "- Units" in text
    assert "install" in text and all(name in text for name in script.packages)
    if language == "python":
        compile(script.code, "script", "exec")
        assert script.code.count("pl.Config.set_tbl_formatting") == 1
    # Two tools never write the same raw file.
    assert script.code.count("data/raw") == script.code.count(f"data/raw/{tool}") > 0


@pytest.mark.parametrize(
    "tool, arguments, warning",
    [
        ("cdc_get_birth_death_counts", {"states": ["New York"]}, "New York City"),
        ("cdc_get_deaths", {"states": ["New York"]}, "leaves out New York City"),
        ("usaspending_get_awards", {"end_year": 2012}, "flood insurance"),
        ("usaspending_get_awards", {"state": "TX"}, "Medicare"),
        ("usaspending_rank_awards", {"by": "state"}, "Medicare"),
        (
            "bls_get_series",
            {"series_ids": ["CES0000000001"]},
            "Thousands of persons, seasonally adjusted",
        ),
        (
            "bls_get_latest",
            {"series_ids": ["LNU04000000"]},
            "Percent, not seasonally adjusted",
        ),
        ("bls_get_latest", {"series_ids": ["XYZ123"]}, "does not know them"),
        (
            "fhfa_get_house_prices",
            {"places": ["TX"], "seasonally_adjusted": False},
            "not seasonally adjusted",
        ),
        (
            "census_get_indicators",
            {"indicators": ["MARTS/44X72/SM/US/SA"]},
            "MARTS: the newest period is advance. Census revises it",
        ),
        ("frb_get_series", {"series_names": ["DTCTL.M"]}, "months are preliminary"),
    ],
)
def test_scripts_keep_the_warnings_of_the_tool(tool, arguments, warning):
    assert warning in header(tool, **arguments)


def test_warnings_that_do_not_apply_are_left_out():
    assert "New York" not in header("cdc_get_birth_death_counts", states=["Texas"])
    assert "flood" not in header("usaspending_get_awards", start_year=2020)
    assert "preliminary" not in header("frb_get_series", series_names=["RIFSPFF_N.M"])
    assert "revises" not in header(
        "census_get_indicators", indicators=["HV/RATE/HOR/US/NSA"]
    )


def test_text_of_the_caller_stays_in_the_comment():
    header("ers_get_food_price_forecasts", item="x\nimport os", year=2025)


@pytest.mark.parametrize(
    "name", ["mcp__unitedstats__bls_get_series", "UnitedStats:bls_get_series"]
)
def test_prefixes_that_call_tool_accepts(name):
    assert reproduce_code(name, {"series_ids": IDS}).tool == "bls_get_series"


def test_the_tools_without_a_script_are_named():
    for tool in (
        "census_get_report_table",
        "nyfed_get_target_changes",
        "us_get_vintage",
    ):
        assert tool not in BUILDERS and tool in reproduce_code_tool.__doc__


def test_bad_requests():
    for tool, arguments in [
        ("plan_query", {}),
        ("bls_get_series", {}),
        ("bls_get_series", {"series_ids": IDS, "latest": True}),
        ("bls_get_series", {"series_ids": ['X"); import os #']}),
    ]:
        with pytest.raises(InvalidInput):
            reproduce_code(tool, arguments)
