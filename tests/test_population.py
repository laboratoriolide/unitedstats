"""Population estimates, run on small copies of the files with a few real figures."""

import asyncio
import csv
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from unitedstats.census import constants, population
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.reproduce.tools import reproduce_code

PARTS = list(population.COLUMNS.values())
SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


def table(codes, change, years, rows):
    parts = [change if part == "NPOPCHG" else part for part in PARTS]
    heading = [*codes, "ESTIMATESBASE2020"]
    heading += [f"{part}{year}" for part in parts for year in years]
    lines = [",".join(heading)]
    for code, base, figures in rows:
        # One list for each year, in the order of PARTS.
        cells = [figures[y][n] for n in range(len(parts)) for y in range(len(years))]
        lines.append(",".join(map(str, [*code, base, *cells])))
    return "\n".join(lines)


def made_up(population_2020, step):
    first = [population_2020, 1, 3, 2, 1, 0, 0, 0, 0]
    return first, [population_2020 + step, step, 5, 4, 1, 2, step - 3, step - 1, 0]


STATE_CODES = ["SUMLEV", "REGION", "DIVISION", "STATE", "NAME"]
COUNTY_CODES = ["SUMLEV", "REGION", "DIVISION", "STATE", "COUNTY", "STNAME", "CTYNAME"]
# The 2026 rows were read in the published files on 2026-12-23, except the regions
# and every 2020 figure, which are made up. So are all the counties but Autauga.
# fmt: off
STATES_2026 = table(STATE_CODES, "NPOPCHG_", [2020, 2026], [
    (["010", 0, 0, "00", "United States"], 331516113, [
        [331577814, 61701, 3, 2, 1, 0, 0, 0, 0],
        [342294771, 507881, 3582967, 3046742, 536225, -28344, 0, -28344, 0]]),
    (["020", 1, 0, "00", "Northeast Region"], 100, made_up(100, 5)),
    (["030", 1, 1, "00", "New England"], 50, made_up(50, 4)),
    (["040", 3, 7, "48", "Texas"], 29149489, [
        [29200000, 50511, 3, 2, 1, 0, 0, 0, 0],
        [31931417, 188429, 381638, 229838, 151800, -26836, 63990, 37154, -525]]),
    (["040", "X", "X", "72", "Puerto Rico"], 3285874, [
        [3281591, -4283, "X", "X", "X", "X", "X", "X", "X"],
        [3175130, -8562, 18411, 32222, -13811, 5249, 0, 5249, 0]]),
])
STATES_2025 = table(STATE_CODES, "NPOPCHG_", [2020, 2025], [
    (["040", 3, 7, "48", "Texas"], 29149458, made_up(29200000, 9)),
])
COUNTIES_2025 = table(COUNTY_CODES, "NPOPCHG", [2020, 2025], [
    (["040", 3, 7, "48", "000", "Texas", "Texas"], 1, made_up(1, 1)),
    (["050", 3, 6, "01", "001", "Alabama", "Autauga County"], 58805, [
        [58900, 95, 3, 2, 1, 0, 0, 0, 0],
        [61920, 444, 730, 599, 131, 66, 245, 311, 2]]),
    (["050", 1, 1, "09", "110", "Connecticut", "Capitol Planning Region"], 900, made_up(900, 10)),
    (["050", 4, 8, "35", "013", "New Mexico", "Doña Ana County"], 200000, made_up(200000, -50)),
    (["050", 3, 7, "48", "201", "Texas", "Harris County"], 4000000, made_up(4000000, 48695)),
    (["050", 3, 7, "48", "301", "Texas", "Loving County"], 60, made_up(60, 30)),
])
# fmt: on
STATES_2021 = table(
    STATE_CODES,
    "NPOPCHG_",
    [2020, 2021],
    [
        (["040", 3, 7, "48", "Texas"], 29145505, made_up(29200000, 9)),
    ],
).replace("NATURALCHG", "NATURALINC")  # as that vintage wrote it
SERVED = {
    "/2020-2021/state/totals/NST-EST2021-alldata.csv": STATES_2021.encode(),
    "/2020-2026/state/totals/NST-EST2026-ALLDATA.csv": STATES_2026.encode(),
    "/2020-2025/state/totals/NST-EST2025-ALLDATA.csv": STATES_2025.encode(),
    "/2020-2025/counties/totals/co-est2025-alldata.csv": COUNTIES_2025.encode(
        "latin-1"
    ),
}


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = SERVED.get(self.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(autouse=True)
def census(server, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(constants, "POPULATION_FILES", server)

    class Today(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 23, tzinfo=UTC)

    monkeypatch.setattr(population, "datetime", Today)
    cache.clear()


def get(places, years=None, vintage=None, **options):
    settings = {"rank_by": None, "top": None, "lowest": False, "min_population": 0}
    return asyncio.run(
        population.get_population(places, years, vintage=vintage, **settings | options)
    )


def test_nation_2026():
    result = get(["United States"])
    year = result.places[0].observations[0]
    assert (result.vintage, year.year, year.changes_since) == (2026, 2026, "2025-07-01")
    assert (year.population, year.change, year.net_migration) == (
        342294771,
        507881,
        -28344,
    )
    assert year.percent_change == 0.1486
    assert "Vintage 2026" in result.citations[0] and not result.warnings


def test_names_and_groups():
    def ids(*places):
        return [p.geo_id for p in get(list(places)).places]

    assert ids("northeast", "New England", "texas") == [
        "0200000US1",
        "0300000US1",
        "0400000US48",
    ]
    assert ids("all states") == ["0400000US48", "0400000US72"]
    assert ids("Doña Ana County, New Mexico") == ["0500000US35013"]
    assert ids("all counties in Texas") == ["0500000US48201", "0500000US48301"]
    with pytest.raises(NotFound, match="Harris County, Texas"):
        get(["Harris, Texas"])
    with pytest.raises(NotFound, match="Write a county as"):
        get(["Houston"])
    with pytest.raises(InvalidInput, match="not cities"):
        get(["all places in Texas"])


def test_one_call_uses_one_vintage():
    result = get(["Texas", "Harris County, Texas"])
    assert result.vintage == 2025 and len(result.citations) == 2
    # From the state file of that vintage, not the copy in the county file.
    assert result.places[0].observations[0].population == 29200009
    assert "States and the nation already have Vintage 2026" in result.warnings[0]
    old = get(["Texas"], vintage=2025)
    assert "superseded" in old.warnings[0]
    with pytest.raises(NotFound, match="The latest is 2025"):
        get(["Harris County, Texas"], vintage=2026)
    with pytest.raises(InvalidInput, match="covers 2020 to 2026, not 2019"):
        get(["Texas"], [2019])


def test_2020_is_not_a_full_year():
    result = get(["Texas"], [2020, 2026])
    first = result.places[0].observations[1]
    assert first.changes_since == "2020-04-01" and first.percent_change is None
    assert "April 1 to July 1" in result.warnings[0]
    with pytest.raises(InvalidInput):
        get(["all states"], [2020], rank_by="change")


def test_empty_cells_and_special_places():
    result = get(["Puerto Rico"], [2020, 2026])
    assert result.places[0].observations[1].births is None
    assert any("does not include Puerto Rico" in w for w in result.warnings)
    towns = get(["all counties in Connecticut"])
    assert any("planning regions" in w for w in towns.warnings)


def test_ranking():
    def names(**options):
        return [p.geography for p in get(["all counties"], **options).places]

    assert names(rank_by="percent_change", top=1) == ["Loving County, Texas"]
    large = {"min_population": 20_000}
    assert names(rank_by="percent_change", top=1, **large) == ["Harris County, Texas"]
    assert names(rank_by="change", lowest=True, top=1) == [
        "Doña Ana County, New Mexico"
    ]
    assert get(["all counties"], rank_by="change", top=1).total_places == 5
    small = "leave out counties under 20,000"
    for options, warned in [
        ({"rank_by": "percent_change"}, True),
        ({"rank_by": "percent_change", **large}, False),
        ({"rank_by": "change"}, False),
    ]:
        found = get(["all counties"], **options).warnings
        assert any(small in w for w in found) == warned
    states = get(["all states"], rank_by="percent_change")
    assert not any(small in w for w in states.warnings)
    with pytest.raises(InvalidInput, match="one year"):
        get(["all counties"], [2020, 2025], rank_by="population")


def test_changed_layout_is_an_error(monkeypatch):
    path = "/2020-2026/state/totals/NST-EST2026-ALLDATA.csv"
    monkeypatch.setitem(SERVED, path, b"SUMLEV,NAME\n010,United States")
    with pytest.raises(UpstreamError, match="not laid out as expected"):
        get(["United States"])


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize(
    "arguments",
    [
        {
            "geographies": ["usa", "northeast", "all states"],
            "years": [2020, 2026],
            "vintage": 2026,
        },
        {
            "geographies": ["Texas", "Doña Ana County, New Mexico", "0500000US01001"],
            "years": [2025],
            "vintage": 2025,
        },
        {"geographies": ["Texas"], "years": [2020, 2021], "vintage": 2021},
        {
            "geographies": ["all counties"],
            "years": [2025],
            "vintage": 2025,
            "rank_by": "percent_change",
            "lowest": True,
            "top": 2,
            "min_population": 1000,
        },
    ],
)
def test_scripts_match_the_tool(language, arguments, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    path = tmp_path / "script"
    code = reproduce_code("census_get_population", arguments, language).scripts[0].code
    path.write_text(code + SAVE[language], encoding="utf-8")
    command = [sys.executable if language == "python" else rscript, str(path)]
    done = subprocess.run(
        command, check=False, cwd=tmp_path, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    fields = [*population.COLUMNS, "percent_change"]
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        found = [
            (r["geo_id"], r["geography"], int(r["year"]))
            + tuple(None if r[f] == "NA" else round(float(r[f]), 4) for f in fields)
            for r in csv.DictReader(file)
        ]
    options = {k: v for k, v in arguments.items() if k != "geographies"}
    expected = [
        (p.geo_id, p.geography, o.year, *(getattr(o, f) for f in fields))
        for p in get(arguments["geographies"], **options).places
        for o in p.observations
    ]
    if "rank_by" not in arguments:
        found, expected = sorted(found), sorted(expected)
    assert found == expected


def test_script_requests_are_checked():
    for arguments in (
        {"geographies": ["Texas"]},
        {"years": [2027], "vintage": 2026},
        {"years": [2025], "vintage": 2026, "rank_by": "luck"},
    ):
        with pytest.raises(InvalidInput):
            reproduce_code("census_get_population", arguments)
