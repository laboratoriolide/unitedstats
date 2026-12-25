"""Call the New York Fed for real: the tools, then the scripts of reproduce_code.

Past figures are compared with values the New York Fed or the FOMC published, and
the scripts with the tool. Exits with an error if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

from unitedstats.core.http import get_json
from unitedstats.nyfed import client
from unitedstats.nyfed.constants import RATES
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# What the API calls each rate in the `type` field of its reply.
TYPES = {name: name for name in ("EFFR", "OBFR", "SOFR", "BGCR", "TGCR")}
TYPES |= dict.fromkeys(("SOFR30", "SOFR90", "SOFR180", "SOFRINDEX"), "SOFRAI")


def script_values(arguments: dict, language: str) -> dict[tuple[str, str], float]:
    result = reproduce_code("nyfed_get_rates", arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language])
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv") as file:
            return {
                (r["rate"], r["date"]): float(r["value"]) for r in csv.DictReader(file)
            }


async def main() -> None:
    problems = []

    def check(label: str, got: object, expected: object) -> None:
        print("ok  " if got == expected else "FAIL", label, got)
        if got != expected:
            problems.append(f"{label}: got {got}, expected {expected}")

    names = list(RATES)
    latest = await client.get_rates(names)
    check("rates with a newest value", [r.rate for r in latest.rates], names)
    for series in latest.rates:
        day = series.observations[0]
        print("    ", series.rate, day.date, day.value, day.target_low, day.target_high)
        age = (datetime.now(UTC).date() - date.fromisoformat(day.date)).days
        check(f"{series.rate} is at most a week old", age <= 7, True)

    for name, rate in RATES.items():
        reply = await get_json(client.request_url(rate.path, None, None), {})
        check(f"type of {name}", reply["refRates"][0]["type"], TYPES[name])
    # From FRED, fred.stlouisfed.org/series/SOFR90DAYAVG and SOFR180DAYAVG.
    day = date(2026, 12, 18)
    averages = await client.get_rates(["SOFR90", "SOFR180"], day, day)
    check(
        "averages of December 18, 2026",
        [r.observations[0].value for r in averages.rates],
        [3.94974, 3.81855],
    )

    # The repo market spike of September 17, 2019.
    spike = date(2019, 9, 17)
    past = await client.get_rates(["EFFR", "SOFR"], spike, spike)
    check(
        "September 17, 2019",
        [r.observations[0].value for r in past.rates],
        [2.30, 5.25],
    )

    # FOMC decisions: seven increases in 2022, eleven cuts in 2001.
    for year, expected in ((2022, {"raised": 7}), (2001, {"lowered": 11})):
        found = await client.get_target_changes(date(year, 1, 1), date(year, 12, 31))
        check(
            f"target changes in {year}",
            dict(Counter(c.direction for c in found.changes)),
            expected,
        )
    history = await client.get_target_changes()
    print("     target now:", history.current_low, history.current_high)
    for change in history.changes[:5]:
        print("    ", change.date, change.direction, change.low, change.high)
    newest = latest.rates[0].observations[0]
    check(
        "target now, in both tools",
        (history.current_low, history.current_high),
        (newest.target_low, newest.target_high),
    )

    arguments = {
        "rates": ["EFFR", "SOFR", "SOFRINDEX"],
        "start_date": "2021-08-02",
        "end_date": "2021-08-13",
    }
    tool = await client.get_rates(
        ["EFFR", "SOFR", "SOFRINDEX"], date(2021, 8, 2), date(2021, 8, 13)
    )
    values = {(r.rate, o.date): o.value for r in tool.rates for o in r.observations}
    check("values in the script comparison", len(values), 30)
    for language in RUNNER:
        same = script_values(arguments, language) == values
        check(f"the {language} script agrees with the tool", same, True)

    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
