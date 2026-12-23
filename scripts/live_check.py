"""Call BLS for real: the tools, then the scripts reproduce_code writes.

The unit tests only prove the code handles the replies we expect. This compares what
the tool, the Python script and the R script get from BLS, and exits with an error if
they differ. It uses 3 of the 25 queries a day BLS allows without a key.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from unitedstats.bls import client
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
    problems += [
        f"the {language} script disagrees with the tool"
        for language in RUNNER
        if script_values(ids, language) != values
    ]
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
