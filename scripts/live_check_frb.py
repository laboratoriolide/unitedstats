"""Call the Federal Reserve Board for real: the tools, then the scripts.

The Board revises its figures, so they are checked against each other (utilization is
production over capacity, total credit is the sum of its parts) and against the
scripts, not against fixed values. Exits with an error if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

from unitedstats.frb import client
from unitedstats.frb.constants import HEADLINES, RELEASES
from unitedstats.planner.topics import BANK_RATES, MATURITIES
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}


def script_values(arguments: dict, language: str) -> dict[tuple[str, str], float]:
    result = reproduce_code("frb_get_series", arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language])
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv") as file:
            return {
                (r["series"], r["date"][:7]): float(r["value"])
                for r in csv.DictReader(file)
            }


async def main() -> None:
    problems = []

    def check(label: str, got: object, expected: object) -> None:
        print("ok  " if got == expected else "FAIL", label, got)
        if got != expected:
            problems.append(f"{label}: got {got}, expected {expected}")

    for release in RELEASES:
        loaded, _ = await client._load(release)
        print(release, len(loaded.series), "series, file of", loaded.last_modified)
        check(f"{release} has its series", len(loaded.series) > 90, True)

    # plan_query writes these names without looking them up.
    planned = [f"RIFLGFC{m}_N.{often}" for m in MATURITIES for often in "BMA"]
    planned += [f"{name}.{often}" for _, name in BANK_RATES for often in "DMA"]
    rates, _ = await client._load("H15")
    missing = [name for name in planned if name not in rates.series]
    check("rates plan_query names that the file lacks", missing, [])

    headlines = await client.search("")
    check("headline series", [m.series_name for m in headlines.matches], [*HEADLINES])
    for found in headlines.matches:
        day = found.last_period if len(found.last_period) == 10 else None
        newest = date.fromisoformat(day or f"{found.last_period}-01")
        age = (datetime.now(UTC).date() - newest).days
        print("    ", found.last_period, found.units, "|", found.title)
        # The quarterly ones come out up to five months after their month.
        check(f"{found.series_name} is recent", age < (12 if day else 250), True)

    names = ["IP.B50001.S", "CAP.B50001.S", "CAPUTL.B50001.S"]
    names += ["DTCTL.M", "DTCTLR.M", "DTCTLN.M", "DTCTL_@%A_BA.M"]
    arguments = {"series_names": names, "start_year": 2019, "end_year": 2025}
    result = await client.get_series(**arguments)
    values = {
        (s.series_name, o.period): o.value
        for s in result.series
        for o in s.observations
    }
    check("values", len(values), 7 * 12 * len(names))
    months = [f"{y}-{m:02}" for y in range(2019, 2026) for m in range(1, 13)]
    ip, cap, use, total, revolving, other, _ = (
        [values[name, month] for month in months] for name in names
    )
    gap = max(abs(100 * a / b - c) for a, b, c in zip(ip, cap, use, strict=True))
    check("utilization is production over capacity", gap < 0.01, True)
    gap = max(abs(a + b - c) for a, b, c in zip(revolving, other, total, strict=True))
    check("total credit is the sum of its parts", gap < 0.1, True)
    fall = 100 * (values[names[0], "2020-04"] / values[names[0], "2020-03"] - 1)
    check("production collapsed in April 2020", -16 < fall < -10, True)

    for language in RUNNER:
        same = script_values(arguments, language) == values
        check(f"the {language} script agrees with the tool", same, True)

    # Published rates: the 10-year yield at its record low and the prime rate at its
    # record high.
    for name, period, expected in (
        ("RIFLGFCY10_N.B", "2020-08-04", 0.52),
        ("RIFLGFCY10_N.M", "1981-09", 15.32),
        ("RIFSPBLP_N.D", "1980-12-19", 21.5),
    ):
        year = int(period[:4])
        found = (await client.get_series([name], year, year)).series[0]
        value = next(o.value for o in found.observations if o.period == period)
        check(f"{name} in {period}", value, expected)
    rates = ["RIFLGFCM03_N.B", "RIFLGFCY10_N.B", "RIFSPBLP_N.D"]
    recent = await client.get_series(rates, latest=5)
    expected = {
        (s.series_name, o.period[:7]) for s in recent.series for o in s.observations
    }
    print("    ", [(s.series_name, s.observations[0]) for s in recent.series])
    for language in RUNNER:
        arguments = {"series_names": rates, "latest": 5}
        same = set(script_values(arguments, language)) == expected
        check(f"the {language} script has the same newest rates", same, True)

    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
