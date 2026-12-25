"""Scripts tied to a dated copy: they run for real against a local archive.

A later copy of every file holds nothing readable, so a script that took the newest
one would fail.
"""

import asyncio
import hashlib
import json
import os
import shutil
import threading
from datetime import UTC, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts import live_check_copies as live
from tests import census_files, frb_files, indicator_files, noaa_files
from tests.test_fhfa import CONTENT as FHFA
from unitedstats.archive import store
from unitedstats.archive.files import FILES
from unitedstats.archive.pins import Pins
from unitedstats.archive.schemas import Copy, Index
from unitedstats.bls.series import BY_ID as BLS_IDS
from unitedstats.census import indicators
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.reproduce import tools
from unitedstats.reproduce.tools import WITH_COPIES, reproduce_code

DAY = "2026-12-24"


def bls_reply():
    rows = [
        {
            "year": str(year),
            "period": f"M{month:02d}",
            # BLS never published October 2025.
            "value": "-" if (year, month) == (2025, 10) else str(year - 1900 + month),
            "footnotes": [{"code": "P"}] if (year, month) == (2026, 11) else [{}],
        }
        for year in range(2026, 2016, -1)
        for month in range(11 if year == 2026 else 12, 0, -1)
    ]
    series = [{"seriesID": s, "data": rows} for s in sorted(BLS_IDS)]
    return json.dumps({"series": series}).encode()


def content(file):
    if file.file_id == live.BLS:
        return bls_reply()
    if file.file_id == live.TRADE:
        return census_files.trade_file()
    if file.file_id == live.FHFA:
        return FHFA
    if file.file_id.startswith("census-indicators-"):
        return indicators.unzip(indicator_files.FILES[file.url])
    if file.file_id.startswith("frb-"):
        return frb_files.G17 if file.file_id == "frb-g17" else frb_files.G19
    rain = file.file_id.endswith("precipitation")
    text = noaa_files.STATE_RAIN if rain else noaa_files.STATE_TEMPERATURE
    return text.encode()


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    """An archive with a good copy of each file, and an unreadable one a week later."""
    folder = tmp_path_factory.mktemp("archive")
    copies = []
    for file in FILES:
        for day, body in ((20, content(file)), (27, b"a revised file")):
            when = datetime(2026, 12, day, 16, tzinfo=UTC)
            seen = datetime(2026, 12, 26, 22, tzinfo=UTC) if day == 20 else when
            copies.append(
                Copy(
                    file_id=file.file_id,
                    source_url=file.url,
                    blob=store.write_copy(folder, file.file_id, when, body),
                    sha256=hashlib.sha256(body).hexdigest(),
                    size=len(body),
                    retrieved_at=when,
                    last_seen_at=seen,
                    last_modified=None,
                )
            )
    store.save_index(folder, Index(copies=copies))
    return folder


@pytest.fixture
def copies(folder):
    return store.load_index(folder).copies


@pytest.fixture(scope="module")
def blobs(folder):
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=folder))
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def needs_r(language):
    if language == "r" and not shutil.which("Rscript"):
        assert not os.environ.get("REQUIRE_R"), "Rscript is not installed"
        pytest.skip("Rscript is not installed")


@pytest.mark.parametrize("language", ["python", "r"])
@pytest.mark.parametrize("case", live.CASES, ids=lambda c: f"{c.tool}-{c.file_id}")
def test_scripts_give_the_figures_of_the_copy(
    case, language, folder, copies, blobs, monkeypatch
):
    needs_r(language)
    monkeypatch.setenv("UNITEDSTATS_ARCHIVE_DIR", str(folder))
    if case.file_id == "census-indicators-mrts":
        # The small file of the tests has other series.
        case = case._replace(arguments={"indicators": ["MRTS/454/SM/US/NSA"]})
    found = asyncio.run(live.differences(case, language, Pins(copies, DAY), blobs))
    assert found == []


def test_every_file_and_tool_with_copies_has_a_case():
    assert {case.file_id for case in live.CASES} == {file.file_id for file in FILES}
    assert {case.tool for case in live.CASES} == set(WITH_COPIES)


@pytest.mark.parametrize("language", ["python", "r"])
def test_another_file_at_the_address_is_refused(language, copies, blobs):
    needs_r(language)
    changed = [copy.model_copy(update={"sha256": "0" * 64}) for copy in copies]
    code = script("bls_get_latest", {"series_ids": ["LNS14000000"]}, changed, language)
    with pytest.raises(RuntimeError, match="not the copy the script was written for"):
        live.run(code.replace(store.BLOBS_URL, blobs), language)


def script(tool, arguments, copies, language="python", day=DAY):
    return reproduce_code(tool, arguments, language, Pins(copies, day)).scripts[0].code


@pytest.mark.parametrize("language", ["python", "r"])
def test_the_script_says_what_it_reads(language, copies):
    series = {"series_ids": ["LNS14000000"]}
    result = reproduce_code("bls_get_series", series, language, Pins(copies, DAY))
    code = result.scripts[0].code
    text = " ".join(code.replace("\n#", " ").split())
    assert f"The figures are those public on {DAY}" in text
    assert "a later run can return different figures" not in text
    assert "BLS.gov cannot vouch" in text
    assert f"data/raw/bls_get_series/{DAY}/" in code
    assert result.source_url.endswith("bls-headline-series-20261220T160000Z.gz")
    assert "api.bls.gov" not in code
    assert ("openssl" in result.scripts[0].packages) == (language == "r")


def test_years_left_out_count_from_the_date_and_not_from_today(copies):
    old = datetime(2024, 5, 2, tzinfo=UTC)
    older = [copy.model_copy(update={"retrieved_at": old}) for copy in copies]
    for tool, arguments in (
        ("bls_get_series", {"series_ids": ["LNS14000000"]}),
        ("bls_get_latest", {"series_ids": ["LNS14000000"]}),
        ("census_get_indicators", {"indicators": ["MARTS/44X72/SM/US/SA"]}),
        ("frb_get_series", {"series_names": ["DTCTL.M"]}),
    ):
        assert "END_YEAR = 2024\n" in script(tool, arguments, older, day="2024-06-01")


@pytest.mark.parametrize(
    "tool, arguments, message",
    [
        ("treasury_get_debt", {}, "as_of works with bls_get_series"),
        ("bls_get_series", {"series_ids": ["CUUR0400SA0"]}, "kept of CUUR0400SA0"),
        (
            "bls_get_series",
            {"series_ids": ["LNS14000000"], "start_year": 2010},
            "starts in 2017",
        ),
        ("frb_get_series", {"series_names": ["RIFLGFCY10_N.B"]}, "H15"),
        ("noaa_get_climate", {"places": ["48201"]}, "county figures"),
        ("noaa_rank_places", {"level": "county", "state": "TX"}, "county figures"),
        (
            "noaa_get_climate",
            {"places": ["TX"], "measure": "maximum_temperature"},
            "NOAA's maximum temperature",
        ),
        (
            "calc_real_values",
            {"source": "treasury", "series_id": "debt/total", "periods": ["FY2025"]},
            "kept of 'debt/total'",
        ),
        (
            "calc_real_values",
            {
                "source": "census",
                "series_id": "acs1/B19013_001/Texas",
                "periods": ["2025"],
            },
            "kept of 'acs1/B19013_001/Texas'",
        ),
    ],
)
def test_what_has_no_copy_is_refused(tool, arguments, message, copies):
    with pytest.raises(InvalidInput, match=message):
        script(tool, arguments, copies)


def test_a_caller_cannot_send_pins():
    arguments = {"series_ids": ["LNS14000000"], "pins": {"copies": []}}
    with pytest.raises(InvalidInput, match="pins"):
        reproduce_code("bls_get_series", arguments)


def test_the_tool(copies, folder, monkeypatch):
    async def read_index():
        return Index(copies=copies)

    def call(as_of):
        arguments = {"partners": ["Ecuador"]}
        return asyncio.run(
            tools.reproduce_code_tool("census_get_trade", arguments, "r", as_of)
        )

    monkeypatch.delenv("UNITEDSTATS_ARCHIVE_DIR", raising=False)
    monkeypatch.setattr(store, "read_index", read_index)
    assert "20261220T160000Z.gz" in call(DAY).scripts[0].code
    assert "census.gov" in call(None).source_url
    with pytest.raises(NotFound, match="first copy of this file dates from 2026-12-20"):
        call("2026-12-19")
    for wrong in ("december", "2999-01-01"):
        with pytest.raises(InvalidInput):
            call(wrong)
    monkeypatch.setenv("UNITEDSTATS_ARCHIVE_DIR", str(folder))
    with pytest.raises(InvalidInput, match="public archive"):
        call(DAY)
