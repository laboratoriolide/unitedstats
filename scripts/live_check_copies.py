"""Run the scripts that reproduce_code ties to a dated copy, on the real copies.

Each script must give what us_get_vintage's own reader finds in the same copy, in
Python and in R. It reads the public archive. With UNITEDSTATS_ARCHIVE_DIR it serves
the copies of that folder instead, as the "Archive" workflow does on a pull request.
"""

import asyncio
import csv
import math
import os
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

from unitedstats.archive import store
from unitedstats.archive.files import BY_ID
from unitedstats.archive.pins import Pins
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
Row = dict[str, str]


class Case(NamedTuple):
    tool: str
    arguments: dict
    file_id: str
    # The series and the period of a row, as the archive writes them.
    series: Callable[[Row], str]
    period: Callable[[Row], str]
    value: str = "value"


def _month(row: Row) -> str:
    return row["date"][:7]


def _bls_period(row: Row) -> str:
    return f"{row['year']}-{row['period'].removeprefix('M')}"


def _indicator_period(row: Row) -> str:
    year, month = row["date"][:4], int(row["date"][5:7])
    if row["indicator"].startswith("HV/"):
        return f"{year}-Q{(month + 2) // 3}"
    return row["date"][:7]


BLS, TRADE, FHFA = "bls-headline-series", "census-trade-country", "fhfa-hpi-master"
CASES = [
    Case(
        "bls_get_series",
        {"series_ids": ["CES0000000001", "LNS14000000"]},
        BLS,
        lambda r: r["series_id"],
        _bls_period,
    ),
    Case(
        "bls_get_latest",
        {"series_ids": ["CUSR0000SA0"]},
        BLS,
        lambda r: r["series_id"],
        _bls_period,
    ),
    Case(
        "calc_real_values",
        {"source": "bls", "series_id": "CES0500000003", "periods": ["2026-09"]},
        BLS,
        lambda r: "CES0500000003",
        lambda r: r["period"],
        "published",
    ),
    # These two read a second copy, with the prices.
    Case(
        "calc_real_values",
        {
            "source": "census",
            "series_id": "trade/exports/Ecuador",
            "periods": ["2025", "2026-09"],
        },
        TRADE,
        lambda r: "3310/exports",
        lambda r: r["period"],
        "published",
    ),
    Case(
        "calc_real_values",
        {"source": "fhfa", "series_id": "purchase-only/TX", "periods": ["2026-Q2"]},
        FHFA,
        lambda r: "purchase-only/quarterly/TX/sa",
        lambda r: r["period"],
        "published",
    ),
    Case(
        "census_get_trade",
        {"partners": ["Ecuador", "World"], "frequency": "monthly"},
        TRADE,
        lambda r: r["code"] + "/exports",
        lambda r: r["period"],
        "exports",
    ),
    *(
        Case(
            "census_get_indicators",
            {"indicators": [file.example_series]},
            file.file_id,
            lambda r: r["indicator"],
            _indicator_period,
        )
        for file in BY_ID.values()
        if file.file_id.startswith("census-indicators-")
    ),
    Case(
        "fhfa_get_house_prices",
        {"places": ["TX", "USA"]},
        FHFA,
        lambda r: f"purchase-only/quarterly/{r['place_id']}/sa",
        lambda r: r["period"],
    ),
    Case(
        "fhfa_rank_house_prices",
        {},
        FHFA,
        lambda r: f"purchase-only/quarterly/{r['place_id']}/sa",
        lambda r: r["period"],
    ),
    Case(
        "frb_get_series",
        {"series_names": ["IP.B50001.S"]},
        "frb-g17",
        lambda r: r["series"],
        _month,
    ),
    Case(
        "frb_get_series",
        {"series_names": ["DTCTL.M"], "latest": 3},
        "frb-g19",
        lambda r: r["series"],
        _month,
    ),
    *(
        Case(
            "noaa_get_climate",
            {"places": ["US", "TX"], "measure": measure, "start_year": 2020},
            f"noaa-state-{measure.replace('_', '-')}",
            lambda r: r["place_id"],
            lambda r: r["period"],
        )
        for measure in ("average_temperature", "precipitation")
    ),
    Case(
        "noaa_rank_places",
        {"month": 7, "year": 2025},
        "noaa-state-average-temperature",
        lambda r: r["place_id"],
        lambda r: f"{r['year']}-07",
    ),
]


def run(code: str, language: str) -> list[Row]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(code + SAVE[language], encoding="utf-8")
        done = subprocess.run(
            [RUNNER[language], str(path)],
            check=False,
            cwd=folder,
            env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
            capture_output=True,
            text=True,
            timeout=300,
        )
        if done.returncode:
            raise RuntimeError(done.stderr)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


async def differences(case: Case, language: str, pins: Pins, blobs: str) -> list[str]:
    """What the script gives that its copy does not have."""
    code = reproduce_code(case.tool, case.arguments, language, pins).scripts[0].code
    rows = await asyncio.to_thread(run, code.replace(store.BLOBS_URL, blobs), language)
    file = BY_ID[case.file_id]
    content = await store.read_copy(pins.copy(case.file_id, case.tool))
    readings = {name: file.read(content, name) for name in set(map(case.series, rows))}
    wrong = [] if rows else ["no rows"]
    for row in rows:
        reading = readings[case.series(row)]
        expected = reading and reading.values.get(case.period(row))
        found = None if row[case.value] == "NA" else float(row[case.value])
        if expected != found and not (
            expected is not None
            and found is not None
            and math.isclose(expected, found, rel_tol=1e-9)
        ):
            wrong.append(f"{case.series(row)} {case.period(row)}: {found}, {expected}")
    print(f"{case.tool} {case.arguments} {language}: {len(rows)} rows, {wrong or 'ok'}")
    return wrong


async def main() -> None:
    blobs = store.BLOBS_URL
    if folder := os.environ.get("UNITEDSTATS_ARCHIVE_DIR"):
        handler = partial(SimpleHTTPRequestHandler, directory=folder)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        blobs = f"http://127.0.0.1:{server.server_port}"
    copies = (await store.read_index()).copies
    problems = []
    for case in CASES:
        for language in RUNNER:
            pins = Pins(copies, f"{datetime.now(UTC):%Y-%m-%d}")
            try:
                wrong = await differences(case, language, pins, blobs)
            except (RuntimeError, ValueError) as exc:
                print(f"FAIL {case.tool} {case.arguments} {language}: {exc}")
                wrong = [str(exc)]
            problems += [f"{case.tool}, {language}: {text}" for text in wrong]
    if missing := set(BY_ID) - {case.file_id for case in CASES}:
        problems.append(f"no script was tried for {missing}")
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems[:50]))
    print("OK")


if __name__ == "__main__":
    asyncio.run(main())
