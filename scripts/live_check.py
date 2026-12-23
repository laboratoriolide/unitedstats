"""Call BLS for real: the tools, then the scripts reproduce_code writes.

The unit tests only prove the code handles the replies we expect. This compares what
the tool, the Python script and the R script get from BLS, and exits with an error if
they differ. It also asks for a sample of the series built from codes. It uses 4 of the
25 queries a day BLS allows without a key.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from unitedstats.bls import client
from unitedstats.bls.catalogue import LOCAL, local_id, turnover_id, wages_id
from unitedstats.bls.series import BY_ID
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}


def script_values(ids: list[str], language: str) -> dict[str, float]:
    result = reproduce_code("bls_get_latest", {"series_ids": ids}, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language])
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv") as file:
            return {r["series_id"]: float(r["value"]) for r in csv.DictReader(file)}


# One of each kind that catalogue.py builds.
BUILT = [
    turnover_id("JO", "R"),
    turnover_id("OS", "L", industry="620000"),
    turnover_id("QU", "R", industry="923000"),
    turnover_id("HI", "R", place="48"),
    turnover_id("TS", "L", place="MW"),
    *(local_id(measure, "48") for measure in LOCAL),
    local_id("03", "06"),
    local_id("03", "72"),
    wages_id("01", "00-0000"),
    *(wages_id(measure, "29-1141") for measure in ("01", "04", "08", "13", "15")),
    wages_id("13", "29-1141", "48"),
    wages_id("13", "29-1141", "72"),
    # No value, only a footnote: teachers have no hourly wage, and this wage is above
    # the highest one BLS publishes.
    wages_id("08", "25-2021"),
    wages_id("15", "29-1242"),
    # The only occupation with wages and no employment.
    wages_id("04", "11-1031"),
]


async def main() -> None:
    ids = list(BY_ID)
    full = await client.get_series(ids)
    print("Warnings:", full.warnings)
    latest = await client.get_latest(ids)
    values = {}
    for series in latest.series:
        newest = series.observations[0]
        values[series.series_id] = newest.value
        print(series.series_id, newest.period, newest.value, series.title)
    problems = [f"no data for {s}" for s in ids if s not in values]
    built = await client.get_series(BUILT)
    print("Warnings:", built.warnings)
    for series in built.series:
        newest = series.observations[0]
        periods = f"{series.observations[-1].period} to {newest.period}"
        print(series.series_id, periods, newest.value, series.title, end=" ")
        print("preliminary" if newest.preliminary else "", newest.footnotes)
    returned = {series.series_id for series in built.series}
    problems += [f"no data for {s}" for s in BUILT if s not in returned]
    problems += [
        f"the {language} script disagrees with the tool"
        for language in RUNNER
        if script_values(ids, language) != values
    ]
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
