"""The Census tools and scripts, run against a local server with small copies."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import census_files
import pytest

from unitedstats.census import acs, archive, constants, report, trade
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


@pytest.fixture(scope="module")
def server():
    served = census_files.files()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = served.get(self.path)
            closed = "/2025/" in self.path and "5YR" in self.path
            self.send_response(200 if body else 401 if closed else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", served
    server.shutdown()


@pytest.fixture(autouse=True)
def census(server, monkeypatch):
    url, _ = server
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(constants, "TRADE_FILE", f"{url}/country.xlsx")
    monkeypatch.setattr(constants, "ACS_FILES", f"{url}/acs")
    monkeypatch.setattr(constants, "REPORT_FILES", f"{url}/report")

    class Today(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 23, tzinfo=UTC)

    monkeypatch.setattr(acs, "datetime", Today)
    cache.clear()


def get_trade(partners, start=None, end=None, frequency="annual"):
    return asyncio.run(trade.get_trade(partners, start, end, frequency))


def get_acs(variables, places=("United States",), years=None, dataset="1-year"):
    return asyncio.run(acs.get_acs(list(variables), list(places), years, dataset))


def test_ecuador_2025():
    result = get_trade(["Ecuador"], 2025, 2025)
    year = result.partners[0].observations[0]
    assert (round(year.exports, 1), round(year.imports, 1)) == (8505.6, 9048.9)
    assert round(year.balance, 1) == -543.3
    assert year.months is None and not result.warnings
    assert "c3310.html" in result.partners[0].citation


def test_incomplete_year_is_flagged():
    result = get_trade(["3310"], 2026)
    year = result.partners[0].observations[0]
    assert year.months == "January to October"
    assert round(year.balance, 1) == 1024.8
    assert "Do not compare" in result.warnings[0]
    months = get_trade(["Ecuador"], frequency="monthly").partners[0].observations
    assert (months[0].period, len(months)) == ("2026-10", 22)


def test_partner_names():
    def code(name):
        return get_trade([name], 2025, 2025).partners[0].code

    assert code("South Korea") == "5800"
    assert code("world") == "0015" and code("EU") == "0003"
    sudan = get_trade(["Sudan"], 2025, 2025)
    assert sudan.partners[0].code == "7321" and "7320" in sudan.warnings[0]
    with pytest.raises(InvalidInput, match="several partners"):
        get_trade(["Korea"])
    with pytest.raises(NotFound):
        get_trade(["Atlantis"])
    everyone = get_trade(["all countries"], 2025, 2025).partners
    assert [p.code for p in everyone] == ["3310", "5790", "5800", "7321"]


def test_world_says_what_it_is_not():
    result = get_trade(["World"], 2025, 2025)
    assert any("not the headline trade deficit" in w for w in result.warnings)
    assert result.units.endswith("goods on a Census basis, not seasonally adjusted")
    assert not get_trade(["Ecuador"], 2025, 2025).warnings


def test_the_adjusted_world_row_is_not_called_unadjusted():
    result = get_trade(["0004"], 2025, 2025)
    assert result.units.endswith("Census basis, seasonally adjusted")
    assert "World, Seasonally Adjusted, http" in result.partners[0].citation
    both = get_trade(["0004", "Ecuador"], 2025, 2025)
    assert both.units.endswith("not seasonally adjusted except code 0004")
    assert "with Ecuador, not seasonally adjusted, " in both.partners[1].citation


def test_archived_trade_reading():
    read = archive.ARCHIVED[0].read
    content = census_files.trade_file()
    exports = read(content, "3310/exports").values
    adjusted = read(content, "0004/exports").units
    assert adjusted.startswith("Millions of") and ", seasonally" in adjusted
    assert round(exports["2025"], 1) == 8505.6 and "2026-10" in exports
    # Neither the incomplete year nor the months to come are figures.
    assert not {"2026", "2026-11"} & set(exports)
    assert round(read(content, "3310/Balance").values["2025"], 1) == -543.3
    for unknown in ("9999/exports", "3310/tariffs", "3310"):
        assert read(content, unknown) is None


def test_median_income_2025():
    result = get_acs(["B19013_001E"])
    figure = result.observations[0]
    assert (figure.period, figure.estimate, figure.margin_of_error) == (
        "2025",
        84780,
        215,
    )
    assert "ACSDT1Y2025.B19013" in result.citations[0]


def test_ecuadorian_origin_two_years():
    result = get_acs(["B03001_021"], years=[2024, 2025])
    assert [(o.period, o.estimate, o.margin_of_error) for o in result.observations] == [
        ("2025", 1068919, 39874),
        ("2024", 1044023, 36540),
    ]
    assert any("calc_difference_test" in w for w in result.warnings)
    dollars = get_acs(["B19013"], years=[2024, 2025]).warnings
    assert any("inflation" in w for w in dollars)
    assert not any("Do not compare them" in w for w in dollars)


def test_codes_are_never_figures():
    places = ["Texas", "doña ana county, new mexico", "1600000US5361115"]
    by_name = {o.geography: o for o in get_acs(["B19013"], places).observations}
    texas = by_name["Texas"]
    assert (texas.estimate, texas.margin_of_error) == (80000, None) and texas.note
    dona_ana = by_name["Doña Ana County, New Mexico"]
    assert dona_ana.estimate is None and "too few" in dona_ana.note
    sammamish = by_name["Sammamish city, Washington"]
    assert sammamish.estimate is None and "250,000 or more" in sammamish.note
    total = get_acs(["B01003_001"]).observations[0]
    assert total.margin_of_error is None and "independent population" in total.note


def test_groups_and_missing_places():
    states = get_acs(["B19013"], ["all states"]).observations
    assert [o.geography for o in states] == ["California", "Texas"]
    counties = get_acs(["B19013"], ["all counties in California"]).observations
    assert [o.geo_id for o in counties] == ["0500000US06037"]
    with pytest.raises(NotFound, match="Close names: Los Angeles County"):
        get_acs(["B19013"], ["Los Angeles"])
    with pytest.raises(NotFound, match=r"The latest are for 2025"):
        get_acs(["B19013"], years=[2026])
    with pytest.raises(InvalidInput):
        get_acs(["B19013"], years=[2019])
    with pytest.raises(InvalidInput):
        get_acs(["income"])


def test_five_year_files_are_read_down_to_counties():
    result = get_acs(["B19013"], ["all counties in California"], dataset="5-year")
    figure = result.observations[0]
    assert (figure.period, figure.estimate) == ("2020-2024", 85000)
    # Census answers HTTP 401, not 404, for the 5-year files it has yet to release.
    with pytest.raises(NotFound, match="latest are for 2024"):
        get_acs(["B19013"], ["United States"], [2025], "5-year")
    missing = get_acs(["B19013"], ["0500000US35013"], [2024], "5-year")
    assert missing.observations[0].estimate is None
    with pytest.raises(NotFound, match="counties only"):
        get_acs(["B19013"], ["Sammamish city, Washington"], [2024], "5-year")


def test_connecticut_changed_its_areas():
    assert not acs.connecticut([2024, 2023], True)
    assert not acs.connecticut([2023, 2021], False)
    assert "planning regions" in acs.connecticut([2023, 2021], True)[0]

    def notes(geographies, years=(2021, 2023)):
        arguments = {
            "variables": ["B01003"],
            "geographies": geographies,
            "years": list(years),
            "dataset": "5-year",
        }
        return " ".join(reproduce_code("census_get_acs", arguments).notes)

    assert "planning regions" in notes(["all counties in Connecticut"])
    assert "planning regions" in notes(["Fairfield County, Connecticut"])
    assert "planning regions" not in notes(["Connecticut"])
    assert "planning regions" not in notes(["all counties in Texas"])
    assert "planning regions" not in notes(["all counties"], (2022, 2023))


def test_search():
    result = asyncio.run(acs.search("people from Ecuador", "1-year", None))
    assert result.matches[0].variable == "B03001_021"
    best = asyncio.run(acs.search("median household income", "1-year", 2024))
    assert best.matches[0].variable == "B19013_001"


def test_labels_keep_the_headings_above():
    lines = acs.parse_lines(census_files._lines_file(2025).encode())
    assert lines["B01002"][0].label == "Median age > Total"


def test_income_report():
    result = asyncio.run(report.get_report_table(1, "All households"))
    row = result.rows[0]
    figures = dict(zip(result.columns, row.values, strict=True))
    assert figures["2025 | Median income (dollars) | Estimate"] == 87460
    assert figures["2025 | Median income (dollars) | Margin of error (±)"] == 1040
    # The asterisk exists only in the number format.
    assert row.significant == ["Percent change in real median income | Estimate"]
    assert row.section == "HOUSEHOLDS" and len(result.columns) == 8
    assert "P60-289" in result.citation


def test_income_report_layout():
    table = asyncio.run(report.get_report_table(1, None))
    rows = {row.label: row for row in table.rows}
    assert not rows["Married-couple"].significant
    metro = rows["Inside metropolitan statistical areas"]
    assert metro.values[-2:] == [None, None] and metro.section == "Residence"
    assert rows["2024"].footnotes == ["3"]
    assert table.notes[1].startswith("2 This number")
    assert len(asyncio.run(report.get_report_table(1, "residence")).rows) == 2
    with pytest.raises(NotFound, match="Sections: HOUSEHOLDS"):
        asyncio.run(report.get_report_table(1, "Martians"))
    with pytest.raises(InvalidInput):
        asyncio.run(report.get_report_table(13, None))


def test_files_are_cached_and_checked(server):
    _, served = server
    assert not get_trade(["Ecuador"]).provenance.cached
    assert get_trade(["Ecuador"]).provenance.cached
    cache.clear()
    original = served["/country.xlsx"]
    try:
        for wrong in (b"<!DOCTYPE html><p>Missing Key", b"not a spreadsheet"):
            served["/country.xlsx"] = wrong
            with pytest.raises(UpstreamError):
                get_trade(["Ecuador"])
    finally:
        served["/country.xlsx"] = original


def run_script(tool, arguments, language, folder):
    done = execute(tool, arguments, language, folder)
    assert done.returncode == 0, done.stderr
    with open(folder / "out.csv", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def execute(tool, arguments, language, folder):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    path = folder / "script"
    code = reproduce_code(tool, arguments, language).scripts[0].code
    path.write_text(code + SAVE[language], encoding="utf-8")
    command = [sys.executable if language == "python" else rscript, str(path)]
    return subprocess.run(
        command, check=False, cwd=folder, capture_output=True, text=True, timeout=60
    )


def number(text):
    return None if text == "NA" else float(text)


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {"partners": ["Ecuador", "South Korea"]},
        {"partners": ["all countries"], "start_year": 2025, "end_year": 2025},
        {"partners": ["ecuador"], "frequency": "monthly"},
        # Sudan has two codes. The tool keeps the one still in use.
        {"partners": ["Sudan"], "start_year": 2011, "end_year": 2025},
        {"partners": ["all countries", "World"], "start_year": 2025},
        {"partners": ["European Union", "0004"], "start_year": 2025},
    ],
)
def test_trade_scripts_match_the_tool(language, arguments, tmp_path):
    rows = run_script("census_get_trade", arguments, language, tmp_path)
    result = get_trade(
        arguments["partners"],
        arguments.get("start_year"),
        arguments.get("end_year"),
        arguments.get("frequency", "annual"),
    )
    expected = {
        (p.code, o.period): (o.exports, o.imports, o.balance)
        for p in result.partners
        for o in p.observations
    }
    found = {
        (r["code"], r["period"]): tuple(
            round(float(r[c]), 6) for c in ("exports", "imports", "balance")
        )
        for r in rows
    }
    assert found == expected


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"partners": ["Ecuador", "European"]}, "European"),
        ({"partners": ["European"]}, "European"),
        ({"partners": ["Ecuador"], "end_year": 1990}, "No data"),
    ],
)
def test_trade_scripts_stop_when_a_partner_is_not_found(
    arguments, message, language, tmp_path
):
    done = execute("census_get_trade", arguments, language, tmp_path)
    assert done.returncode != 0 and message in done.stderr
    assert not (tmp_path / "out.csv").exists()


@pytest.mark.parametrize("language", ["python", "r"])
def test_acs_scripts_read_every_county(language, server, tmp_path):
    """A 5-year file with more lines before the last county than any real one."""
    _, served = server
    folder = "/acs/2024/table-based-SF"
    table = f"{folder}/data/5YRData/acsdt5y2024-b01003.dat"
    names = f"{folder}/documentation/Geos20245YR.txt"
    last = "0500000US72153"
    made_up = [f"0500000US99{n:04}" for n in range(5000)]
    changed = {
        table: "\n".join(
            [
                "GEO_ID|B01003_E001|B01003_M001",
                *(f"{code}|1|1" for code in [*made_up, last]),
                "0600000US0100190171|3|3",
            ]
        ),
        names: "\n".join(
            [
                census_files.GEO_HEADING,
                *(f"ACSSF|US|050|00|{code}|Place {code}" for code in [*made_up, last]),
                "ACSSF|US|060|00|0600000US0100190171|A smaller place",
            ]
        ),
    }
    original = {path: served[path] for path in changed}
    served |= {path: text.encode() for path, text in changed.items()}
    try:
        arguments = {
            "variables": ["B01003_001"],
            "geographies": [last],
            "years": [2024],
            "dataset": "5-year",
        }
        rows = run_script("census_get_acs", arguments, language, tmp_path)
    finally:
        served |= original
    assert [row["geo_id"] for row in rows] == [last]


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {"variables": ["B03001"], "years": [2024, 2025]},
        {
            "variables": ["B19013_001"],
            "geographies": [
                "all states",
                "Doña Ana County, New Mexico",
                "1600000US5361115",
            ],
            "years": [2025],
        },
        {
            "variables": ["B19013_001"],
            "geographies": ["usa", "all counties in California"],
            "years": [2024],
            "dataset": "5-year",
        },
    ],
)
def test_acs_scripts_match_the_tool(language, arguments, tmp_path):
    rows = run_script("census_get_acs", arguments, language, tmp_path)
    result = get_acs(
        arguments["variables"],
        arguments.get("geographies", ["United States"]),
        arguments["years"],
        arguments.get("dataset", "1-year"),
    )
    expected = {
        (o.variable, o.geo_id, o.geography, o.period[-4:]): (
            o.estimate,
            o.margin_of_error,
        )
        for o in result.observations
    }
    found = {
        (r["variable"], r["geo_id"], r["geography"], r["year"]): (
            number(r["estimate"]),
            number(r["margin_of_error"]),
        )
        for r in rows
    }
    assert found == expected


def test_script_requests_are_checked():
    code = reproduce_code("census_get_trade", {"partners": ['X"); import os #']})
    assert r'["X\"); import os #"]' in code.scripts[0].code
    for tool, arguments in [
        ("census_get_acs", {"variables": ["B19013"]}),
        ("census_get_acs", {"variables": ["x"], "years": [2025]}),
        ("census_get_trade", {"partners": []}),
        ("census_get_report_table", {"table": 1}),
    ]:
        with pytest.raises(InvalidInput):
            reproduce_code(tool, arguments)
