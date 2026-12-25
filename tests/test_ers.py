"""Offline tests of the USDA Economic Research Service files."""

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
from ers_files import (
    FARM_ROWS,
    FILES,
    OLD_RELEASE,
    OUTLOOK_CSV,
    PAGES,
    RELEASE,
    SHEETS,
    farm_zip,
    workbook,
)

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.ers import farm, files, food, security
from unitedstats.ers.constants import FARM_PAGE, SITE
from unitedstats.reproduce.tools import reproduce_code


@pytest.fixture(autouse=True)
def downloads(monkeypatch):
    cache.clear()
    urls = []
    served = {SITE + path: content for path, content in (PAGES | FILES).items()}

    async def get(url):
        urls.append(url)
        return Download(served[url], datetime(2026, 12, 24, tzinfo=UTC))

    monkeypatch.setattr(files, "get_file", get)
    monkeypatch.setattr(files, "get_page", get)
    yield urls
    cache.clear()


def run(coroutine):
    return asyncio.run(coroutine)


# Food prices


def test_food_prices():
    result = run(food.get_prices())
    first = result.items[0]
    assert (first.item, first.part_of) == ("All food", None)
    assert first.latest.model_dump() == {
        "month": "2026-11",
        "from_previous_month": 0.3,
        "from_year_earlier": 3.4,
        "year_to_date": 2.8,
    }
    assert [(f.year, f.midpoint) for f in first.forecasts] == [(2026, 2.9), (2027, 2.8)]
    assert (first.forecasts[0].lower_bound, first.forecasts[0].upper_bound) == (2.8, 3)
    assert [(a.year, a.percent_change) for a in first.annual] == [
        (2025, 2.9),
        (2024, 2.3),
    ]
    assert result.items[1].part_of == "Food at home"
    assert (result.released, result.next_release) == ("2026-12-23", "2027-01-25")
    assert "updated 2026-12-23" in result.citation
    assert not result.provenance.cached
    assert run(food.get_prices()).provenance.cached


def test_food_history_and_names():
    result = run(food.get_prices(["other"], start_year=2023))
    assert [(a.year, a.percent_change) for a in result.items[0].annual] == [
        (2025, 0.9),
        (2024, 0.6),
        (2023, 6.6),
    ]
    with pytest.raises(InvalidInput, match="Sugar and sweets"):
        run(food.get_prices(["quinoa"]))
    with pytest.raises(InvalidInput):
        run(food.get_prices(["%"]))


def test_item_without_a_forecast():
    result = run(food.get_prices(stage="producer"))
    assert result.items[0].forecasts == []
    assert any("no forecast for Unprocessed" in w for w in result.warnings)


def test_past_forecasts():
    result = run(food.get_past_forecasts("other foods", 2027))
    assert [(f.made, f.midpoint) for f in result.forecasts] == [
        ("2026-12", 3.5),
        ("2026-11", 1.8),
    ]
    assert result.actual is None and "Left out 2026-09" in result.warnings[0]
    old = run(food.get_past_forecasts("All food", 2003))
    assert "not what ERS published" in old.warnings[0]
    eggs = run(food.get_past_forecasts("eggs", 2025))
    first = eggs.forecasts[0]
    assert (first.lower_bound, first.midpoint, first.upper_bound) == (-22.2, 4.7, 42.4)
    assert eggs.actual == 21.9 and "2024-09 wrongly" in eggs.warnings[0]
    with pytest.raises(NotFound):
        run(food.get_past_forecasts("All food", 1990))


# Farm finances


def test_farm_series_places_and_forecasts():
    result = run(farm.get_series(["fiantfi--p"], ["United States", "California"]))
    nation, california = result.series
    # With states, the last year is the newest that has them.
    assert [(o.year, o.value, o.forecast) for o in nation.observations] == [
        (2025, 162767630, False),
        (2024, 128059279, False),
    ]
    assert california.place == "California"
    assert california.units == "Thousands of dollars"
    alone = run(farm.get_series(["FIANTFI--P"])).series[0].observations
    assert [(o.year, o.forecast) for o in alone][:2] == [(2026, True), (2025, False)]
    assert result.released == "2026-12-02"


def test_newest_release_wins_whatever_the_order_on_the_page():
    links = [RELEASE, OLD_RELEASE]
    for order in (links, links[::-1]):
        cache.put(FARM_PAGE, "".join(f'<a href="{x}">' for x in order), 60)
        assert run(farm.get_series(["FIANTFI--P"])).released == "2026-12-02"


def test_constant_dollars_match_the_change_ers_reports():
    """ERS: net farm income falls $24.9 billion, 14.8 percent, in real terms."""
    result = run(farm.get_series(["FIANTFI--P"], None, 2025, 2026, True))
    now, before = (o.value for o in result.series[0].observations)
    assert result.series[0].units == "Thousands of 2026 dollars"
    assert round((now - before) / 1e6, 1) == -24.9
    assert round((now / before - 1) * 100, 1) == -14.8
    with pytest.raises(InvalidInput, match="1910"):
        run(farm.get_series(["FIANTFI--P"], None, 1910, 2026, True))


def test_farm_units_and_titles():
    ids = ["RTASODAEXP", "RTAPROP--P", "FBACI--AFP", "CRAAC--VAP"]
    found = run(farm.get_series(ids)).series
    assert [s.units for s in found] == [
        "Percent",
        "Ratio",
        "Thousands of dollars per farm",
        "Thousands of dollars",
    ]
    assert found[3].title == "Cash receipts value, all commodities, all"


def test_all_states_ranks_them():
    result = run(farm.get_series(["FIANTFI--P"], ["all states"]))
    assert [(s.place, len(s.observations)) for s in result.series] == [
        ("California", 1)
    ]
    assert "Alabama" in result.warnings[0] and "more" in result.warnings[0]


def test_farm_search():
    assert run(farm.search("farm profit")).matches[0].series_id == "FIANTFI--P"
    match = run(farm.search("commodities")).matches[0]
    assert (match.series_id, match.state_years) == ("CRAAC--VAP", None)
    assert len(run(farm.search("")).matches) == 3
    assert run(farm.search("zebra")).matches == []


def test_wrong_farm_requests():
    with pytest.raises(NotFound, match="ers_search_farm_series"):
        run(farm.get_series(["XXXXXXXXXX"]))
    with pytest.raises(NotFound, match="states none"):
        run(farm.get_series(["RTASODAEXP"], ["Texas"]))
    for arguments in ((['X"); #'],), (["FIANTFI--P"], ["Ontario"]), ([],)):
        with pytest.raises(InvalidInput):
            run(farm.get_series(*arguments))


# Food security


def test_national_food_security():
    result = run(security.get_security())
    assert [(r.period, r.food_insecure_percent) for r in result.rows] == [
        ("2024", 13.7),
        ("2001", 10.7),
    ]
    assert any("2024 is the last year" in w for w in result.warnings)
    south = run(security.get_security(group="south")).rows[0]
    assert (south.group, south.food_insecure_thousands) == (
        "Census geographic region: South",
        7838,
    )
    children = run(security.get_security(group="children")).rows[0]
    assert (children.total_thousands, children.food_insecure_percent) == (72179, 19.5)


def test_group_takes_the_closest_reading():
    groups = ["Children, by", "Home: With children", "Home: With no children"]
    assert security.match_group("children", groups) == groups[:1]
    assert security.match_group("With children", groups) == groups[1:2]
    assert security.match_group("children home", groups) == groups[1:]


def test_state_food_security():
    result = run(security.get_security(["CA", "Washington"]))
    assert [(r.place, r.period, r.food_insecure_percent) for r in result.rows] == [
        ("United States", "2022-2024", 13.3),
        ("California", "2022-2024", 12.5),
        ("Washington", "2022-2024", 11.0),
    ]
    assert result.rows[1].food_insecure_margin_of_error == 0.82
    assert len(run(security.get_security(["CA"], None, 2008)).rows) == 4


def test_wrong_security_requests():
    with pytest.raises(NotFound, match="2024 is the last year"):
        run(security.get_security(start_year=2025, end_year=2026))
    with pytest.raises(InvalidInput, match="nation only"):
        run(security.get_security(["CA"], "south"))
    with pytest.raises(InvalidInput, match="Groups: "):
        run(security.get_security(group="zebra"))


# Layouts


def test_changed_layouts(monkeypatch):
    with pytest.raises(UpstreamError):
        food.parse_outlook(OUTLOOK_CSV.replace(b"Attribute", b"Measure"))
    with pytest.raises(UpstreamError):
        food.parse_forecasts(b'"a","b"\r\n"c","d"\r\n', 2020)
    with pytest.raises(UpstreamError):
        farm.read_catalogue(b"not a zip")
    renamed = [("2026", "US", "FIACANTFI--P", *FARM_ROWS[0][3:])]
    with pytest.raises(UpstreamError, match="does not hold the state"):
        farm.read_catalogue(farm_zip(renamed))
    with pytest.raises(UpstreamError):
        security.parse(b"not a workbook")
    with pytest.raises(UpstreamError):
        security.parse(workbook({k: SHEETS[k] for k in list(SHEETS)[:2]}))
    with pytest.raises(UpstreamError, match="no longer links"):
        run(files.links_on(SITE + "/data-products/food-price-outlook", "nope"))


# check_answer


def cite(series_id, period, value, **more):
    return CitedFigure(
        source="ers", series_id=series_id, period=period, value=value, **more
    )


def test_check_answer():
    figures = [
        cite("food/consumer/Other foods", "2025", "0.9", unit="percent"),
        cite("food/consumer/Other foods", "2027", "3.5"),
        cite("farm/FIANTFI--P/US", "2025", "162.8", unit="billion dollars"),
        cite("farm/FIANTFI--P/California", "2025", "25.6", unit="million dollars"),
        cite("security/food_insecure/CA", "2022-2024", "12.5", margin_of_error="0.82"),
        cite("security/very_low/US", "2024", "5.4"),
        cite("security/food_insecure/US", "2022-2024", "13.3"),
        cite("farm/FIANTFI--P", "2025", "1"),
        cite("fish/a/b", "2025", "1"),
    ]
    result = run(check_answer("What were they in each year?", figures))
    assert result.confirmed == [0, 1, 2, 4, 5, 6]
    assert [(p.figure, p.check) for p in result.problems] == [
        (3, "scale"),
        (7, "series"),
        (8, "series"),
    ]
    assert [n.figure for n in result.notes if "is a forecast" in n.note] == [1]


# Scripts


@pytest.fixture(scope="module")
def fake_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write((PAGES | FILES)[self.path])

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


SCRIPTS = [
    (
        "ers_get_food_prices",
        {"items": ["sugar"]},
        ("item", "measure", "percent"),
        [("Sugar and sweets", "Annual 2025", "5.1")],
        13,
    ),
    (
        # The words in another order, as the tool takes them.
        "ers_get_food_prices",
        {"items": ["sweets, sugar"]},
        ("item", "measure", "percent"),
        [("Sugar and sweets", "Annual 2025", "5.1")],
        13,
    ),
    (
        "ers_get_food_price_forecasts",
        {"item": "Other foods", "year": 2027},
        ("year_made", "month_made", "bound", "percent"),
        [("2026", "12", "midpoint", "3.5")],
        6,
    ),
    (
        "ers_get_farm_finances",
        {"series_ids": ["FIANTFI--P"], "places": ["CA", "US"], "end_year": 2025},
        ("series", "state", "year", "value", "unit"),
        [
            ("FIANTFI--P", "CA", "2025", "25626787", "$1,000"),
            ("FIANTFI--P", "US", "2024", "128059279", "$1,000"),
        ],
        4,
    ),
    (
        "ers_get_farm_finances",
        {"series_ids": ["FIANTFI--P"], "constant_dollars": True},
        ("year", "forecast", "constant_dollars"),
        # 162,767,630 at a price index of 96.621.
        [("2026", "TRUE", "143577781"), ("2025", "FALSE", "168459889.7")],
        3,
    ),
    (
        "ers_get_farm_finances",
        {"series_ids": ["FIANTFI--P"], "places": ["all states"]},
        ("state", "year", "forecast"),
        [("CA", "2025", "FALSE")],
        1,
    ),
    (
        "ers_get_food_security",
        {"places": ["California", "US"]},
        ("State", "Food insecurity prevalence"),
        [("CA", "12.470827"), ("CA", "12"), ("US", "12.2"), ("US", "13.341644")],
        4,
    ),
]


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool, arguments, columns, expected, length", SCRIPTS)
def test_script_runs(
    tool, arguments, columns, expected, length, language, fake_server, tmp_path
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

    def plain(text):
        try:
            return f"{float(text):g}" if float(text) < 1e5 else f"{float(text):.0f}"
        except ValueError:
            return text.upper()

    with open(tmp_path / "out.csv") as file:
        rows = [tuple(plain(row[c]) for c in columns) for row in csv.DictReader(file)]
    assert len(rows) == length
    assert {tuple(map(plain, row)) for row in expected} <= set(rows)


def test_scripts_cannot_hold_code():
    text = 'x"\n import os #'
    result = reproduce_code(
        "ers_get_food_price_forecasts", {"item": text, "year": 2027}
    )
    for script in result.scripts:
        assert "\n import os" not in script.code
