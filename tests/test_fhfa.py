"""Offline tests on a small file in the layout of FHFA's master file."""

import asyncio
import csv
import math
import os
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.fhfa import archive, client, constants, tools
from unitedstats.reproduce.tools import reproduce_code

HEADER = (
    "hpi_type,hpi_flavor,frequency,level,place_name,place_id,yr,period,"
    "index_nsa,index_sa,rstderr,note\n"
)
US, STATE, METRO = "USA or Census Division", "State", "MSA"
SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}


def quarters(start, growth, flavor, level, name, code, kind="traditional", note=""):
    """21 quarters from 2021-Q3 to 2026-Q3. The adjusted index is 1 point higher."""
    lines = []
    for n in range(21):
        value = start + growth * n
        year, quarter = 2021 + (n + 2) // 4, (n + 2) % 4 + 1
        adjusted = "" if flavor == "all-transactions" else f"{value + 1:.2f}"
        error = "1.25" if flavor == "all-transactions" else ""
        lines.append(
            f'{kind},{flavor},quarterly,{level},"{name}",{code},{year},{quarter},'
            f"{value:.2f},{adjusted},{error},{note}\n"
        )
    return "".join(lines)


CONTENT = (
    HEADER
    + "".join(
        f"traditional,purchase-only,monthly,{US},United States,USA,{y},{m},"
        f"{400 + n:.2f},{410 + n:.2f},,\n"
        for n, (y, m) in enumerate(
            [(2025, m) for m in range(8, 13)] + [(2026, m) for m in range(1, 10)]
        )
    )
    + f"traditional,purchase-only,monthly,{US},Mountain Division,DV_MT,1991,1,100.00,100.00,,\n"
    + quarters(300, 2, "purchase-only", US, "United States", "USA")
    + quarters(200, 1, "purchase-only", US, "Pacific Division", "DV_PAC")
    + quarters(200, 5, "purchase-only", STATE, "Texas", "TX")
    + quarters(200, -1, "purchase-only", STATE, "Alaska", "AK", note="\t")
    + quarters(200, 3, "purchase-only", STATE, "Texas", "TX", "distress-free")
    + quarters(100, 4, "purchase-only", METRO, "Austin-Round Rock, TX", "12420")
    + quarters(100, 1, "all-transactions", METRO, "Abilene, TX", "10180")
    + quarters(150, 2, "all-transactions", METRO, "Coeur d'Alene, ID", "17660")
    + "traditional,all-transactions,quarterly,MSA,"
    + '"Abilene, TX",10180,1975,1,-,,-,\n'
    # FHFA warns about single quarters, not about a whole series.
    + "traditional,expanded-data,quarterly,MSA,"
    + '"Abilene, TX",10180,1991,1,100.00,100.00,,Note: Fewer than 1000 records\n'
    + 'traditional,expanded-data,quarterly,MSA,"Abilene, TX",10180,1991,2,101.00,101.00,,\t\n'
    # FHFA leaves out some early quarters of some metros: here, 1980-Q3.
    + "".join(
        f'traditional,all-transactions,quarterly,MSA,"Albany, OR",10540,{y},{q},'
        f"{v},,1.00,\n"
        for y, q, v in [(1980, 1, 80), (1980, 2, 90), (1980, 4, 99), (1981, 1, 100)]
    )
).encode()


@pytest.fixture(autouse=True)
def fake_file(monkeypatch):
    cache.clear()

    async def get_file(url):
        assert url == constants.FILE
        return Download(CONTENT, datetime(2026, 12, 24, tzinfo=UTC))

    monkeypatch.setattr(client, "get_file", get_file)


def prices(*places, **arguments):
    return asyncio.run(tools.fhfa_get_house_prices(list(places), **arguments))


def rank(**arguments):
    return asyncio.run(tools.fhfa_rank_house_prices(**arguments))


def test_state_by_name_or_code():
    result = prices("texas", "TX")
    assert [p.place_id for p in result.places] == ["TX"]
    texas = result.places[0]
    # The distress-free version of Texas is not mixed in: it would read 261.
    newest = texas.observations[0]
    assert (newest.period, newest.value) == ("2026-Q3", 301)
    assert newest.change_previous == round((301 / 296 - 1) * 100, 2)
    assert newest.change_year == round((301 / 281 - 1) * 100, 2)
    assert [o.period for o in texas.observations][-1] == "2025-Q3"
    assert texas.units == "Index" and texas.seasonally_adjusted
    assert "Source: FHFA HPI®, purchase-only index, Texas (TX)" in texas.citation
    assert result.provenance.notice == constants.NOTICE
    assert not result.provenance.cached and prices("TX").provenance.cached


def test_monthly_and_base():
    usa = prices("USA", frequency="monthly").places[0]
    assert len(usa.observations) == 13
    assert usa.observations[0].period == "2026-09"
    assert usa.observations[0].change_year == round((423 / 411 - 1) * 100, 2)
    mountain = prices("DV_MT", frequency="monthly").places[0]
    assert mountain.units == "Index, 1991-01=100"
    # No month before it in the file, so no change is made up.
    assert mountain.observations[0].change_previous is None


def test_dates():
    def periods(**arguments):
        return [o.period for o in prices("AK", **arguments).places[0].observations]

    assert periods(start="2025-q4", end="2026-Q1") == ["2026-Q1", "2025-Q4"]
    assert periods(start="2022", end="2022")[::3] == ["2022-Q4", "2022-Q1"]


def test_warning_belongs_to_its_quarter():
    abilene = prices("10180", index="expanded-data", start="1991").places[0]
    assert [o.note for o in abilene.observations] == [None, "Fewer than 1000 records"]


def test_all_transactions_has_no_adjusted_version():
    result = prices("10180", index="all-transactions", start="1975")
    abilene = result.places[0]
    assert not abilene.seasonally_adjusted
    assert "not adjust" in result.warnings[0]
    # The blank quarter of 1975 is left out.
    assert len(abilene.observations) == 21
    assert abilene.observations[0].standard_error == 1.25


def test_missing_quarter_gives_no_change():
    albany = prices("10540", index="all-transactions", start="1980").places[0]
    assert [o.change_previous for o in albany.observations] == [1.01, None, 12.5, None]
    assert albany.observations[0].change_year == 25


def test_wrong_requests():
    for bad in (
        {"start": "2026-09"},
        {"start": "2026-Q5"},
        {"start": "2026", "end": "2025"},
        {"index": "expanded-data", "frequency": "monthly"},
    ):
        with pytest.raises(InvalidInput):
            prices("USA", **bad)
    with pytest.raises(InvalidInput):
        prices(" ")
    with pytest.raises(NotFound, match="12420"):
        prices("Round Rock")
    with pytest.raises(NotFound, match="all-transactions quarterly"):
        prices("Abilene, TX")
    with pytest.raises(NotFound, match="runs from 2021-Q3"):
        prices("TX", end="1980")


def test_a_city_is_its_metro():
    assert [p.place_id for p in prices("Austin").places] == ["12420"]


def test_search():
    result = asyncio.run(tools.fhfa_search_places("texas"))
    assert [p.place_id for p in result.matches] == ["TX"]
    both = asyncio.run(tools.fhfa_search_places("tx"))
    assert [p.place_id for p in both.matches] == ["TX", "10180", "12420"]
    assert both.matches[1].available[0].first_period == "2021-Q3"
    assert not asyncio.run(tools.fhfa_search_places("%")).matches


def test_ranking():
    result = rank()
    assert [(r.rank, r.place_id) for r in result.rows] == [(1, "TX"), (2, "AK")]
    assert result.period == "2026-Q3" and result.places_ranked == 2
    assert result.rows[0].change_five_years == round((301 / 201 - 1) * 100, 2)
    assert result.united_states.change_year == round((341 / 333 - 1) * 100, 2)
    assert [r.rank for r in rank(order="lowest", limit=1).rows] == [2]
    assert [r.place_id for r in rank(level="division").rows] == ["DV_PAC"]
    with pytest.raises(NotFound):
        rank(period="1980-Q1")
    for bad in ({"period": "2026"}, {"limit": 0}):
        with pytest.raises(InvalidInput):
            rank(**bad)


def test_changed_layout_is_an_error():
    repeated = CONTENT + CONTENT.splitlines(keepends=True)[-1]
    for content in (b"a,b\n1,2\n", HEADER.encode(), b"\xff\xfe", repeated):
        with pytest.raises(UpstreamError):
            client.parse(content)


def test_archive_reads_a_copy():
    file = archive.ARCHIVED[0]
    reading = file.read(CONTENT, file.example_series)
    assert reading.values["2026-09"] == 423
    assert file.read(CONTENT, "purchase-only/quarterly/TX/nsa").values["2026-Q3"] == 300
    for unknown in ("TX", "purchase-only/quarterly/ZZ/sa", "a/b/c/d"):
        assert file.read(CONTENT, unknown) is None


CASES = [
    ("fhfa_get_house_prices", {"places": ["Texas", "AK"]}),
    ("fhfa_get_house_prices", {"places": ["USA"], "frequency": "monthly"}),
    (
        "fhfa_get_house_prices",
        {
            "places": ["Abilene, TX"],
            "index": "all-transactions",
            "start": "1975",
            "end": "2025",
        },
    ),
    (
        "fhfa_get_house_prices",
        {"places": ["10540"], "index": "all-transactions", "start": "1980"},
    ),
    (
        "fhfa_get_house_prices",
        {"places": ["Coeur d'Alene, ID"], "index": "all-transactions"},
    ),
    ("fhfa_rank_house_prices", {}),
    (
        "fhfa_rank_house_prices",
        {"period": "2026-Q2", "order": "lowest", "limit": 1, "rank_by": "quarter"},
    ),
]


@pytest.fixture(scope="module")
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(CONTENT)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("tool, arguments", CASES)
def test_scripts_match_the_tool(tool, arguments, language, server, tmp_path):
    rscript = shutil.which("Rscript")
    if language == "r" and not rscript:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    code = reproduce_code(tool, arguments, language).scripts[0].code
    path = tmp_path / "script"
    text = code.replace(constants.FILE, server) + SAVE[language]
    path.write_text(text, encoding="utf-8")
    done = subprocess.run(
        [sys.executable if language == "python" else rscript, str(path)],
        check=False,
        cwd=tmp_path,
        env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    with open(tmp_path / "out.csv", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    wanted = flat(asyncio.run(getattr(tools, tool)(**arguments)))
    assert len(rows) == len(wanted)
    for row, expected in zip(rows, wanted, strict=True):
        for name, value in expected.items():
            assert same(row[name], value), (name, row, expected)


def flat(result):
    if hasattr(result, "rows"):
        return [r.model_dump(exclude={"name", "note"}) for r in result.rows]
    return [
        {"place_id": p.place_id, **o.model_dump(exclude={"standard_error", "note"})}
        for p in sorted(result.places, key=lambda p: p.place_id)
        for o in p.observations
    ]


def same(text, value):
    if value is None:
        return text == "NA"
    if isinstance(value, str):
        return text == value
    return math.isclose(float(text), value, abs_tol=0.0101)


def test_scripts_refuse_code_in_a_place():
    for place in ('"); import os #', "a\\", "a\nb"):
        with pytest.raises(InvalidInput):
            reproduce_code("fhfa_get_house_prices", {"places": [place]})
