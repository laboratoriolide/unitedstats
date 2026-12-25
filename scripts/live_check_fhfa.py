"""Read FHFA's real file: the tools, then the scripts reproduce_code writes.

It compares the tools with the figures FHFA printed in its 2026Q3 report, checks the
layout and the base periods, and compares what the Python and R scripts return with
the tools. It exits with an error if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from collections import Counter
from itertools import pairwise
from pathlib import Path

from unitedstats.fhfa import client, tools
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    ("fhfa_get_house_prices", {"places": ["USA", "Texas", "12420"], "start": "1991"}),
    ("fhfa_get_house_prices", {"places": ["USA"], "frequency": "monthly"}),
    (
        "fhfa_get_house_prices",
        {"places": ["10180", "CA"], "index": "all-transactions", "start": "1975"},
    ),
    # These two miss some quarters in their early years.
    (
        "fhfa_get_house_prices",
        {
            "places": ["Albany, OR", "Anchorage, AK"],
            "index": "all-transactions",
            "start": "1975",
        },
    ),
    ("fhfa_rank_house_prices", {"level": "metro", "limit": 100}),
    ("fhfa_rank_house_prices", {"index": "expanded-data", "order": "lowest"}),
]
# fhfa.gov/document/d/hpi/fhfa-house-price-index-report-2026q3, read 2026-12-24:
# one-quarter, one-year and five-year changes, seasonally adjusted.
REPORT = {
    ("state", "AK"): (1.13, 8.23, 31.91),
    ("state", "CT"): (1.34, 5.41, 47.13),
    ("state", "DC"): (-2.21, -4.24, -4.92),
    ("state", "AZ"): (-0.28, 0.29, 18.54),
    ("metro", "Greensboro-High Point, NC"): (3.96, 8.86, 47.25),
    ("metro", "Fresno, CA"): (-1.04, -3.30, 19.47),
}
problems: list[str] = []


def expect(what: str, found: float | None, wanted: float) -> None:
    print(f"{what}: {found} (FHFA printed {wanted})")
    if found is None or abs(found - wanted) > 0.011:
        problems.append(f"{what} is {found}, not {wanted}")


def layout(master: client.Master) -> None:
    for (index, frequency), places in sorted(master.items()):
        print(index, frequency, dict(Counter(s.level for s in places.values())))
        for level in sorted({s.level for s in places.values()}):
            group = [s for s in places.values() if s.level == level]
            base = client._base(index, frequency, level)
            off = [s.name for s in group if s.index(False).get(base) != 100]
            firsts = [min(s.index(False)) for s in group if s.index(False)]
            notes = {v.note for s in group for v in s.values.values() if v.note}
            adjusted = sum(bool(s.index(True)) for s in group)
            print(
                f"  {level}: from {min(firsts)}, {adjusted} of {len(group)} adjusted, "
                f"{len(off)} not 100 in {base} {off[:3]}, "
                f"notes {sorted(notes)[:3]}"
            )
            gaps = [
                s.name
                for s in group
                if any(client.shift(b, 1) != a for a, b in pairwise(sorted(s.values)))
            ]
            print(f"  {len(gaps)} with missing periods {gaps[:3]}")


async def report() -> None:
    newest = await tools.fhfa_rank_house_prices()
    if newest.period != "2026-Q3":
        # Later releases revise 2026-Q3, so the report no longer applies.
        print(f"The file is at {newest.period}: the 2026Q3 report is not compared.")
        return
    for level in ("state", "metro"):
        ranking = await tools.fhfa_rank_house_prices(level, limit=100)
        for (group, place), wanted in REPORT.items():
            if group != level:
                continue
            row = next(r for r in ranking.rows if place in (r.place_id, r.name))
            found = (row.change_quarter, row.change_year, row.change_five_years)
            for what, one, other in zip(
                ("quarter", "year", "5 years"), found, wanted, strict=True
            ):
                expect(f"{place}, {what}", one, other)
    print("States ranked:", newest.places_ranked, [r.name for r in newest.rows[:5]])
    assert newest.united_states is not None
    expect("US, quarter", newest.united_states.change_quarter, 0.66)
    expect("US, year", newest.united_states.change_year, 2.52)


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    code = reproduce_code(tool, arguments, language).scripts[0].code
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(code + SAVE[language], encoding="utf-8")
        subprocess.run(
            [RUNNER[language], str(path)],
            cwd=folder,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


def same(text: str, value: str | float | None) -> bool:
    if value is None:
        return text == "NA"
    if isinstance(value, str):
        return text == value
    return abs(float(text) - value) < 0.0101


async def scripts() -> None:
    for tool, arguments in CASES:
        result = await getattr(tools, tool)(**arguments)
        if hasattr(result, "rows"):
            wanted = [r.model_dump(exclude={"name", "note"}) for r in result.rows]
        else:
            wanted = [
                {
                    "place_id": p.place_id,
                    **o.model_dump(exclude={"standard_error", "note"}),
                }
                for p in sorted(result.places, key=lambda p: p.place_id)
                for o in p.observations
            ]
        for language in RUNNER:
            rows = script_rows(tool, arguments, language)
            print(f"{tool} {arguments} {language}: {len(rows)} rows")
            if len(rows) != len(wanted) or not all(
                same(row[name], value)
                for row, expected in zip(rows, wanted, strict=True)
                for name, value in expected.items()
            ):
                problems.append(f"the {language} script of {tool} {arguments} differs")


async def main() -> None:
    master, _, _ = await client._load()
    layout(master)
    await report()
    usa = (await tools.fhfa_get_house_prices(["USA"], frequency="monthly")).places[0]
    print(usa.observations[0], usa.units, usa.citation, sep="\n")
    await scripts()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
