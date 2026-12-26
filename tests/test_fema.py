"""Offline tests, against a stand-in for OpenFEMA with rows copied from it."""

import asyncio
import csv
import json
import os
import runpy
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

import pytest

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.fema import client, tools
from unitedstats.fema.constants import BASE, DECLARATIONS, NOTICE, SUMMARIES
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


def _rows(dataset, text):
    """One row per line, in the order of the dataset's fields. '-' is a null."""
    rows = []
    for line in text.strip().splitlines():
        row = dict(zip(dataset.fields, line.split("|"), strict=True))
        rows.append({k: None if v == "-" else v for k, v in row.items()})
    return rows


def _amount(text):
    return text and (float(text) if "." in text else int(text))


# The declarations 4482 and 3355, and their amounts, are made up. The tool trims every
# text, so some of 4482's end in a space.
DISASTERS = [
    row
    | {
        "disasterNumber": int(row["disasterNumber"]),
        "declarationDate": f"{row['declarationDate']}T00:00:00.000Z",
    }
    for row in _rows(
        DECLARATIONS,
        """
5001|2012-08-04|IAN FIRE|Fire Management|OK|Oklahoma|Fire
5000|2012-08-03|FREEDOM FIRE|Fire Management|OK|Oklahoma|Fire
4827|2024-09-28|TROPICAL STORM HELENE|Major Disaster|NC|North Carolina|Tropical Storm
4673|2022-09-29|HURRICANE IAN|Major Disaster|FL|Florida|Hurricane
4482|2020-03-22|COVID-19 PANDEMIC|Major Disaster |CA |California|Biological
4339|2017-09-20|HURRICANE MARIA|Major Disaster|PR|Puerto Rico|Hurricane
4337|2017-09-10|HURRICANE IRMA|Major Disaster|FL|Florida|Hurricane
4332|2017-08-25|HURRICANE HARVEY|Major Disaster|TX|Texas|Hurricane
3355|2017-09-20|HURRICANE MARIA |Emergency|PR|Puerto Rico|Hurricane
1603|2005-08-29|HURRICANE KATRINA|Major Disaster|LA|Louisiana|Hurricane
2|1953-05-15|TORNADO & HEAVY RAINFALL|Major Disaster|TX|Texas|Tornado
1|1953-05-02|TORNADO|Major Disaster|GA|Georgia|Tornado
""",
    )
]
AMOUNTS = [
    {k: _amount(v) for k, v in row.items()}
    for row in _rows(
        SUMMARIES,
        """
5000|-|-|490873.82|-
4827|161046|568523033.15|2919088268.47|266918856.71
4673|387131|1150184644.38|2916591482.16|371052599.96
4482|-|-|1000000000.10|0
4339|475314|1336693929.1|35603118197.29|681569573.6
4337|774683|1020966938.16|2397573198|515911408.25
4332|373085|1656932722.84|2990951694.06|600442431.84
3355|-|-|-|-
1603|736020|5247228011.37|13587444380.48|1684602381.57
""",
    )
]
ROWS = {DECLARATIONS.entity: DISASTERS, SUMMARIES.entity: AMOUNTS}


def answer(entity, params):
    rows = ROWS[entity]
    page = rows[: int(params["$top"])]
    return {
        "metadata": {"entityname": entity, "count": len(rows)},
        entity: [{f: r[f] for f in params["$select"].split(",")} for r in page],
    }


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    cache.clear()
    made = []

    async def get(url, params):
        made.append(url)
        return answer(url.removeprefix(BASE), params)

    monkeypatch.setattr(client, "get_json", get)
    return made


def run(tool, **arguments):
    return asyncio.run(getattr(tools, tool)(**arguments))


def test_fetch_continues_after_a_short_page(monkeypatch):
    asked = []

    async def get(url, params):
        asked.append(params.copy())
        start = int(params.get("$skip", 0))
        return {
            "metadata": {"count": 3},
            DECLARATIONS.entity: [
                {"disasterNumber": n} for n in range(start + 1, min(start + 2, 3) + 1)
            ],
        }

    monkeypatch.setattr(client, "get_json", get)
    rows = asyncio.run(client._fetch(DECLARATIONS))
    assert [r["disasterNumber"] for r in rows] == [1, 2, 3]
    assert asked[1]["$skip"] == "2"
    assert all(p["$orderby"] == "disasterNumber" for p in asked)


@pytest.mark.parametrize("second_page", [[], [{"disasterNumber": 1}]])
def test_fetch_refuses_empty_or_repeated_pages(monkeypatch, second_page):
    async def get(url, params):
        page = second_page if "$skip" in params else [{"disasterNumber": 1}]
        return {"metadata": {"count": 2}, DECLARATIONS.entity: page}

    monkeypatch.setattr(client, "get_json", get)
    with pytest.raises(UpstreamError, match="empty or repeated page"):
        asyncio.run(client._fetch(DECLARATIONS))


def test_python_script_refuses_incomplete_data(monkeypatch, tmp_path):
    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            return json.dumps(
                {"metadata": {"count": 2}, DECLARATIONS.entity: [{"disasterNumber": 1}]}
            ).encode()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: Reply())
    script = reproduce_code("fema_get_disaster_totals", {}, "python").scripts[0].code
    path = tmp_path / "script.py"
    path.write_text(script)
    with pytest.raises(ValueError, match="incomplete"):
        runpy.run_path(str(path))


def test_totals_by_year(calls):
    result = run("fema_get_disaster_totals")
    assert [r.year for r in result.rows] == [2024, 2022, 2020, 2017, 2012, 2005, 1953]
    year = result.rows[3]
    assert (year.declarations, year.major_disasters, year.emergencies) == (4, 3, 1)
    assert year.people_approved == 1623082
    assert year.public_assistance == 40991643089.35
    assert year.total_assistance == 46804160093.14
    assert year.state is None
    assert result.provenance.notice == NOTICE
    assert "v1" in result.citation and "UTC" in result.citation
    assert run("fema_get_disaster_totals").provenance.cached and len(calls) == 2


def test_years_without_amounts_are_null_and_flagged():
    result = run("fema_get_disaster_totals", end_year=1953)
    assert result.rows[0].declarations == 2
    assert result.rows[0].total_assistance is None
    assert any("no amounts for 2 of these 2" in w for w in result.warnings)
    assert any("from 1999 on" in w for w in result.warnings)
    recent = run("fema_get_disaster_totals", start_year=2022).warnings
    assert not any("1999" in w or "no amounts" in w for w in recent)


def test_covid_is_flagged_unless_it_shows():
    def flagged(**arguments):
        warnings = run(
            "fema_get_disaster_totals", start_year=2020, **arguments
        ).warnings
        return any("$1,000,000,000 of the total" in w for w in warnings)

    assert flagged()
    assert not flagged(group_by=["incident_type"])
    assert not flagged(incident_types=["biological"])


def test_states_are_ranked_by_aid():
    rows = run("fema_get_disaster_totals", group_by=["state"], start_year=2000).rows
    assert [r.state for r in rows][:3] == ["Puerto Rico", "Louisiana", "Florida"]
    assert run("fema_get_disaster_totals", group_by=[]).rows[0].declarations == 12


def test_filters_take_codes_names_and_types():
    rows = run("fema_get_disaster_totals", states=["pr", "Texas"], start_year=2000).rows
    assert [(r.year, r.declarations) for r in rows] == [(2017, 3)]
    found = run("fema_search_disasters", declaration_types=["fire"]).disasters
    assert [(d.name, d.total_assistance) for d in found] == [
        ("IAN FIRE", None),
        ("FREEDOM FIRE", 490873.82),
    ]
    with pytest.raises(InvalidInput, match="Puerto Rico"):
        run("fema_search_disasters", states=["Ontario"])
    with pytest.raises(InvalidInput, match="Tropical Storm"):
        run("fema_search_disasters", incident_types=["Cyclone"])


def test_search():
    result = run("fema_search_disasters", order_by="largest", limit=2)
    assert result.matches == 12
    assert [d.disaster_number for d in result.disasters] == [4339, 1603]
    assert run("fema_search_disasters").disasters[0].name == "TROPICAL STORM HELENE"
    for query in ("maria", "4339"):
        found = run("fema_search_disasters", query=query).disasters
        assert 4339 in [d.disaster_number for d in found]
    with pytest.raises(NotFound, match="incident_types"):
        run("fema_search_disasters", query="Zelda")


def test_a_storm_is_found_under_any_type():
    def found(query):
        result = run("fema_search_disasters", query=query)
        warned = any("any type of storm" in w for w in result.warnings)
        return [d.disaster_number for d in result.disasters], warned

    assert found("Hurricane Helene") == ([4827], True)
    # A fire of the same name is not the storm.
    assert found("tropical storm Ian") == ([4673], True)
    assert found("Helene") == ([4827], False)
    assert len(found("hurricane")[0]) == 6 and not found("hurricane")[1]


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("fema_get_disaster_totals", {"start_year": 2020, "end_year": 2019}),
        ("fema_get_disaster_totals", {"states": []}),
        ("fema_get_disaster_totals", {"declaration_types": []}),
        ("fema_search_disasters", {"limit": 0}),
    ],
)
def test_bad_arguments(tool, arguments):
    with pytest.raises(InvalidInput):
        run(tool, **arguments)
    with pytest.raises(InvalidInput):
        reproduce_code(tool, arguments)


def test_nothing_found_gives_the_dates():
    with pytest.raises(NotFound, match="1953-05-02 to 2024-09-28"):
        run("fema_get_disaster_totals", start_year=2030)


def test_a_cut_reply_and_a_new_type_are_errors(monkeypatch):
    async def cut(url, params):
        return answer(url.removeprefix(BASE), params | {"$top": "3"})

    monkeypatch.setattr(client, "get_json", cut)
    with pytest.raises(UpstreamError, match="but sent 3"):
        run("fema_get_disaster_totals")

    async def renamed(url, params):
        reply = answer(url.removeprefix(BASE), params)
        reply[url.removeprefix(BASE)][0]["declarationType"] = "Catastrophe"
        return reply

    monkeypatch.setattr(client, "get_json", renamed)
    with pytest.raises(UpstreamError, match="Catastrophe"):
        run("fema_get_disaster_totals")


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
    with open(folder / "out.csv") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("fema_get_disaster_totals", {}),
        ("fema_get_disaster_totals", {"group_by": []}),
        ("fema_get_disaster_totals", {"group_by": ["state"], "states": ["pr", "TX"]}),
        ("fema_get_disaster_totals", {"group_by": ["state"], "states": ["ca"]}),
        (
            "fema_get_disaster_totals",
            {"group_by": ["incident_type", "state", "year"], "start_year": 2000},
        ),
        ("fema_search_disasters", {}),
        (
            "fema_search_disasters",
            {
                "query": "Hurricane",
                "end_year": 2020,
                "incident_types": ["hurricane"],
                "declaration_types": ["major_disaster", "emergency"],
                "order_by": "largest",
                "limit": 4,
            },
        ),
        ("fema_search_disasters", {"query": "4339"}),
        ("fema_search_disasters", {"query": "Hurricane Helene"}),
        ("fema_search_disasters", {"query": "Tropical Storm Ian"}),
    ],
)
def test_scripts_match_the_tools(tool, arguments, language, server, tmp_path):
    result = run(tool, **arguments)
    expected = result.rows if hasattr(result, "rows") else result.disasters
    rows = script_rows(reproduce_code(tool, arguments, language), server, tmp_path)
    assert len(rows) == len(expected) > 0
    for row, tool_row in zip(rows, expected, strict=True):
        for name, text in row.items():
            value = getattr(tool_row, name)
            if value is None:
                assert text == "NA"
            elif isinstance(value, str):
                assert text == value
            else:
                # R writes 15 digits.
                assert float(text) == pytest.approx(value, rel=1e-14)


def test_scripts_of_totals_say_that_covid_is_in_them():
    def said(**arguments):
        notes = reproduce_code("fema_get_disaster_totals", arguments).notes
        return any("COVID-19" in note for note in notes)

    assert said() and said(group_by=["state"])
    assert not said(group_by=["incident_type"]) and not said(incident_types=["Fire"])
