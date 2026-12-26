"""Offline tests of the Federal Reserve Board's releases."""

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
from frb_files import G17, G19, H15

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import Download
from unitedstats.frb import client
from unitedstats.frb.archive import ARCHIVED
from unitedstats.frb.constants import RELEASES
from unitedstats.frb.parse import parse
from unitedstats.reproduce.tools import reproduce_code

FILES = {RELEASES["G17"].url: G17, RELEASES["G19"].url: G19, RELEASES["H15"].url: H15}


@pytest.fixture(autouse=True)
def downloads(monkeypatch):
    cache.clear()
    urls = []

    async def get_file(url):
        urls.append(url)
        day = datetime(2026, 12, 24, tzinfo=UTC)
        return Download(FILES[url], day, day.replace(day=16))

    monkeypatch.setattr(client, "get_file", get_file)
    yield urls
    cache.clear()


def get(*args):
    return asyncio.run(client.get_series(*args))


def search(query):
    return [m.series_name for m in asyncio.run(client.search(query)).matches]


def test_titles_units_and_periods():
    found = parse(G17) | parse(G19)
    assert {n: (s.title, s.units, s.seasonally_adjusted) for n, s in found.items()} == {
        "IP.B50001.S": ("Industrial production: Total index", "Index 2022=100", True),
        "IP.B50001.S.Q": ("Industrial production: Total index", "Index 2022=100", True),
        "IP.TB56400.A": (
            "Industrial production: Finished processing--gross value",
            "Index 2022=100",
            None,
        ),
        "MVA.TOTASS.S": (
            "Motor vehicles: Total motor vehicle assemblies",
            "Millions of units, annual rate",
            True,
        ),
        "IP.G21.S": (
            "Industrial production: Mining (NAICS = 21)",
            "Index 2022=100",
            True,
        ),
        "CAPUTL.B50001.S": ("Capacity utilization: Total index", "Percent", True),
        "GVIP.T50030.S": (
            (
                "Gross value of products: Final products and nonindustrial supplies--gross "
                "value"
            ),
            "Billions of 2017 dollars, annual rate",
            True,
        ),
        "DTCTL_@%A_BA.M": (
            (
                "Percent change of total consumer credit, seasonally adjusted at an annual "
                "rate"
            ),
            "Percent",
            True,
        ),
        "DTCTL.M": (
            "Total consumer credit owned and securitized, seasonally adjusted level",
            "Millions of dollars",
            True,
        ),
        "DTCTLVENA_N.M": (
            (
                "Average amount financed for new car loans at finance companies, not "
                "seasonally adjusted"
            ),
            "Dollars",
            False,
        ),
    }
    assert list(found["IP.B50001.S"].values) == ["1919-01", "2026-11"]
    assert list(found["IP.B50001.S.Q"].values) == ["2026-Q3"]
    assert list(found["IP.TB56400.A"].values) == ["2025"]


def test_values_citation_and_cache(downloads):
    result = get(["ip.b50001.s", "DTCTL.M"], 2026, 2026)
    production, credit = result.series
    assert "newest months are preliminary" in result.warnings[-1]
    assert [(o.period, o.value) for o in production.observations] == [
        ("2026-11", 102.2902)
    ]
    assert credit.observations[0].value == 5224398.15
    assert "Board of Governors" in production.citation
    assert "IP.B50001.S, file of 2026-12-16" in production.citation
    assert "Public domain" in result.provenance.licence
    assert not result.provenance.cached
    assert get(["IP.B50001.S"], 2026).provenance.cached and len(downloads) == 2


def test_levels_of_consumer_credit_have_breaks():
    assert any("December 2024" in w for w in get(["DTCTL.M"], 2026).warnings)
    for name in ("DTCTL_@%A_BA.M", "IP.B50001.S"):
        assert not any("December 2024" in w for w in get([name], 2026).warnings)
    assert not client.has_breaks("DTCTL_XDF_BA.M")


def test_months_without_a_value_are_left_out_and_reported():
    result = get(["DTCTLVENA_N.M"], 2026, 2026)
    observations = result.series[0].observations
    assert [o.period for o in observations] == ["2026-09", "2026-06"]
    assert "2 of the 4 periods" in result.warnings[0]


def test_wrong_requests():
    assert "NOPE.M is not in the G19" in get(["DTCTL.M", "NOPE.M"], 2026).warnings[0]
    with pytest.raises(NotFound, match="runs from 2025 to 2025"):
        get(["IP.TB56400.A"], 1990, 1991)
    for arguments in (
        ([],),
        (['X"); import os #'],),
        (["IP.B50001.S"], 2026, 2020),
        ([f"IP.{n}" for n in range(26)],),
    ):
        with pytest.raises(InvalidInput):
            get(*arguments)


def test_too_many_values(monkeypatch):
    monkeypatch.setattr(client.constants, "MAX_OBSERVATIONS", 1)
    with pytest.raises(InvalidInput, match="2 values"):
        get(["IP.B50001.S"], 1919, 2026)


def test_search():
    assert search("factory capacity use")[0].startswith("CAPUTL")
    assert search("Total industrial production")[0] == "IP.B50001.S"
    assert search("cars built")[0] == "MVA.TOTASS.S"
    assert search("consumer debt growth")[0] == "DTCTL_@%A_BA.M"
    assert search("zebra") == []
    assert "DTCTL.M" in search("")


def test_changed_layout():
    with pytest.raises(UpstreamError, match="layout"):
        parse(b"not a zip")
    with pytest.raises(UpstreamError, match="layout"):
        parse(G19.replace(b"FREQ=", b"FRXQ="))


def test_archive_reads_one_series():
    g17, g19 = ARCHIVED
    assert g17.read(G17, g17.example_series).values["2026-11"] == 102.2902
    assert g19.read(G19, "dtctlvena_n.m").values["2026-07"] is None
    assert g19.read(G19, "NOPE") is None


@pytest.fixture
def fake_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(next(FILES[u] for u in FILES if u.endswith(self.path)))

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.parametrize("language", ["python", "r"])
def test_script_runs(language, fake_server, tmp_path):
    runner = sys.executable if language == "python" else shutil.which("Rscript")
    if not runner:
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")
    arguments = {
        "series_names": ["IP.B50001.S", "DTCTL_@%A_BA.M", "DTCTLVENA_N.M"],
        "end_year": 2026,
        "latest": 1,
    }
    code = reproduce_code("frb_get_series", arguments, language).scripts[0].code
    save = {
        "python": '\ndata.write_csv("out.csv")\n',
        "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
    }
    path = tmp_path / "script"
    path.write_text(
        code.replace("https://www.federalreserve.gov", fake_server) + save[language]
    )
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
    with open(tmp_path / "out.csv") as file:
        rows = {
            (r["series"], r["date"]): float(r["value"]) for r in csv.DictReader(file)
        }
    assert rows == {
        ("IP.B50001.S", "2026-11-30"): 102.2902,
        ("DTCTL_@%A_BA.M", "2026-10-31"): 1.42,
        ("DTCTLVENA_N.M", "2026-09-30"): 42734.14,
    }


def test_interest_rates():
    found = parse(H15)
    assert set(found) == {
        "RIFLGFCY10_N.B",
        "RIFLGFCY10_N.M",
        "RIFLGFCY10_N.A",
        "RIFSPBLP_N.B",
        "RIFSPBLP_N.D",
    }
    ten = found["RIFLGFCY10_N.B"]
    assert (ten.units, ten.frequency) == ("Percent", "business days")
    assert ten.seasonally_adjusted is None
    assert ten.title == (
        "Market yield on U.S. Treasury securities at 10-year constant maturity, quoted "
        "on investment basis"
    )
    result = get(["RIFLGFCY10_N.B"], None, None, 2)
    assert [(o.period, o.value) for o in result.series[0].observations] == [
        ("2026-12-22", 5.02),
        ("2026-12-21", 5.02),
    ]
    assert not result.warnings
    assert "H.15 Selected Interest Rates" in result.series[0].citation
    assert search("10-year treasury yield")[:2] == ["RIFLGFCY10_N.M", "RIFLGFCY10_N.B"]
    with pytest.raises(InvalidInput, match="at least 1"):
        get(["RIFLGFCY10_N.B"], None, None, 0)


def test_a_series_that_stopped_says_so():
    warnings = get(["RIFSPBLP_N.B"], None, None, 1).warnings
    assert warnings == [
        (
            "The newest value of RIFSPBLP_N.B is for 1955-08-04. The Board has published "
            "none since, in a file that runs to 2026-12-22."
        )
    ]
