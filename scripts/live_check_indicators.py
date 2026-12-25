"""Ask Census for the indicator files for real: the tools, then the scripts.

Census revises its figures, so they are checked against each other (a total is the sum
of its parts, a percent change follows from the levels) and against the scripts. The
headlines of November 2026 are checked while they are the newest. Exits with an error
if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

from unitedstats.census import archive, indicators
from unitedstats.core.cache import approximate_size
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# In the releases of 2026-12-16 (CB26-203) and 2026-12-17, read on 2026-12-25.
RELEASED = {
    "MARTS/44X72/SM/US/SA": 748_700,
    "MARTS/44X72/MPCSM/US/SA": 0.0,
    "RESCONST/ASTARTS/TOTAL/US/SA": 1_191,
    "RESCONST/ASTARTS/SINGLE/US/SA": 786,
    "RESCONST/ACOMPLETIONS/TOTAL/US/SA": 1_109,
    "RESCONST/STARTS/TOTAL/US/NSA": 90.6,
}
# The release said 1,191. The file of 2026-12-23 has 1,214: Census revises permits a few
# days after the release, by 3.8 percent or less on average.
PERMITS = 1_191
# How old the newest period may be, in days from its first one.
MAX_AGE = {"MARTS": 85, "MRTS": 115, "RESCONST": 95, "VIP": 125, "HV": 230}


def script_values(names: list[str], language: str) -> dict[tuple[str, str], float]:
    arguments = {"indicators": names, "start_year": 2020, "end_year": 2025}
    result = reproduce_code("census_get_indicators", arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language])
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv") as file:
            return {
                (r["indicator"], r["date"]): float(r["value"])
                for r in csv.DictReader(file)
            }


def first_day(period: str) -> date:
    year, part = period.split("-")
    month = int(part[1]) * 3 - 2 if part[0] == "Q" else int(part)
    return date(int(year), month, 1)


async def main() -> None:
    problems = []

    def check(label: str, got: object, expected: object) -> None:
        print("ok  " if got == expected else "FAIL", label, got)
        if got != expected:
            problems.append(f"{label}: got {got}, expected {expected}")

    every: dict[str, indicators.Series] = {}
    for program in indicators.PROGRAMS:
        loaded = await indicators.load(program)
        found = loaded.value.series
        every |= found
        megabytes = approximate_size(loaded) / 1024**2
        print(f"{program}: {len(found)} series, {megabytes:.0f} MB, "
              f"updated {loaded.value.updated}")  # fmt: skip
        newest = max(p for s in found.values() for p in s.published())
        age = (datetime.now(UTC).date() - first_day(newest)).days
        check(f"{program} {newest} is recent", age < MAX_AGE[program], True)

    headlines = (await indicators.search("")).matches
    check("headline series", [m.indicator for m in headlines], [*indicators.HEADLINES])
    for m in headlines:
        value = every[m.indicator].published()[m.last_period]
        print("    ", m.indicator, m.last_period, value, m.units, "|", m.title)

    for name, value in RELEASED.items():
        published = every[name].published()
        if max(published) == "2026-11":
            got = published["2026-11"]
            close = abs(got - value) <= (50 if value > 100_000 else 0.05)
            check(f"{name} is as released ({value})", close, True)

    permits = every["RESCONST/APERMITS/TOTAL/US/SA"].published()
    if max(permits) == "2026-11":
        close = abs(permits["2026-11"] / PERMITS - 1) < 0.05
        check("building permits are near the release", close, True)

    def follows(change: str, level: str) -> None:
        """The published percent change is the one between two published levels."""
        levels = every[level].published()
        periods = sorted(levels)
        before = dict(zip(periods[1:], periods, strict=False))
        gaps = [
            abs(v - 100 * (levels[p] / levels[before[p]] - 1))
            for p, v in every[change].published().items()
            if p >= "2015"
        ]
        check(f"{change} follows from {level}", max(gaps) < 0.051, True)

    follows("MARTS/44X72/MPCSM/US/SA", "MARTS/44X72/SM/US/SA")
    follows("MARTS/44X72/MPCSM/US/NSA", "MARTS/44X72/SM/US/NSA")
    follows("VIP/XXXX/MPCT/US/SA", "VIP/AXXXX/T/US/SA")

    def adds_up(total: str, parts: list[str], within: float) -> None:
        values = [every[name].published() for name in parts]
        gaps = [
            abs(v - sum(part[p] for part in values))
            for p, v in every[total].published().items()
            if p >= "2015"
        ]
        check(f"{total} is the sum of its parts", max(gaps) <= within, True)

    adds_up(
        "MARTS/44X72/SM/US/NSA", ["MARTS/44000/SM/US/NSA", "MARTS/722/SM/US/NSA"], 2
    )
    adds_up("VIP/AXXXX/T/US/SA", ["VIP/AXXXX/V/US/SA", "VIP/AXXXX/P/US/SA"], 2)
    adds_up("VIP/AXXXX/T/US/SA", ["VIP/A00XX/T/US/SA", "VIP/ANRXX/T/US/SA"], 2)
    regions = [f"RESCONST/STARTS/TOTAL/{r}/NSA" for r in ("NO", "MW", "SO", "WE")]
    adds_up("RESCONST/STARTS/TOTAL/US/NSA", regions, 0.3)
    owners = every["HV/ESTIMATE/OWNOCC/US/NSA"].published()
    homes = every["HV/ESTIMATE/OCC/US/NSA"].published()
    rate = every["HV/RATE/HOR/US/NSA"].published()
    gap = max(abs(100 * owners[p] / homes[p] - rate[p]) for p in rate if p >= "2022")
    check("the homeownership rate is owners over households", gap < 0.11, True)

    kept = [f for f in archive.ARCHIVED if f.file_id.startswith("census-indicators")]
    check("files to archive", len(kept), len(indicators.PROGRAMS))
    for file in kept:
        reading = file.read((await file.download()).content, file.example_series)
        same = reading and reading.values == every[file.example_series].values
        check(f"{file.file_id} is readable from the archive", same, True)

    names = ["MARTS/44X72/SM/US/SA", "MARTS/44X72/MPCSM/US/SA", "MRTS/45111/SM/US/NSA"]
    names += ["RESCONST/ASTARTS/TOTAL/US/SA", "VIP/XXXX/T/US/NSA", "HV/RATE/HOR/NE/NSA"]
    result = await indicators.get_indicators(names, 2020, 2025)
    values = {
        (s.indicator, f"{first_day(o.period)}"): o.value
        for s in result.series
        for o in s.observations
    }
    check("values", len(values), 5 * 72 + 24)
    for language in RUNNER:
        same = script_values(names, language) == values
        check(f"the {language} script agrees with the tool", same, True)

    # The codes in place of a number, and the kinds of value and error they stand for.
    for program in indicators.PROGRAMS:
        raw = await indicators.files.get_file(indicators.URL + program)
        lines = indicators.unzip(raw.content).decode().splitlines()
        codes: dict[str, set[str]] = {}
        for line in lines[lines.index("DATA") + 2 :]:
            _, _, kind, error, _, _, value = line.split(",")
            if value.strip("().").isalpha():
                codes.setdefault(value, set()).add(f"type {kind} error {error}")
        print(program, "codes:", codes)

    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
