"""Call USDA's SNAP files for real: the tools, then the scripts.

Every workbook since fiscal 1989 is read. States must add up to the nation, months to
their year, and the years must agree with USDA's separate annual summary. Exits with an
error if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.calc.adjust import calc_per_person
from unitedstats.fna import files, snap
from unitedstats.fna.constants import FIRST_YEAR, NATION, STATES
from unitedstats.fna.snap import TWO_TOTALS
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got)
    if got != expected:
        problems.append(f"{label}: got {got}, expected {expected}")


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    result = reproduce_code(tool, arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language])
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv") as file:
            return list(csv.DictReader(file))


async def check_files() -> None:
    started = time.monotonic()
    _, members, years = await snap.read_years(FIRST_YEAR, 9999)
    print(f"{len(years)} workbooks in {time.monotonic() - started:.1f} seconds")
    newest = max(members)
    check("no year is missing", sorted(years), list(range(FIRST_YEAR, newest + 1)))
    _, costs = await files.load_costs()
    print("summary as of", costs.as_of, "newest file as of", years[newest].as_of)
    check("every file has its date", all(y.as_of for y in years.values()))
    for number, year in years.items():
        nation = year.places[NATION]
        months = [p for p in nation if not p.startswith("FY")]
        total = nation[f"FY{number}"]
        check(f"{number} months", len(months) == 12 or number == newest)
        for field in ("persons", "households", "benefits"):
            values = [getattr(nation[m], field) for m in months]
            whole = sum(values) / (1 if field == "benefits" else len(months))
            check(
                f"{number} {field} of the months",
                abs(whole - getattr(total, field)) < 20,
            )
            for period in nation:
                parts = [
                    getattr(year.places[s][period], field) or 0
                    for s in STATES
                    if period in year.places[s]
                ]
                gap = sum(parts) - getattr(nation[period], field)
                if abs(gap) > 20:
                    check(f"{period} {field}: states less the nation", gap, 0)
        lacking = [
            f"{s} {m}" for s in STATES for m in months if m not in year.places[s]
        ]
        check(f"{number} months that states lack", lacking, [])
        if number in costs.years:
            summary = costs.years[number]
            people = total.persons / 1000 - summary.persons_thousands
            dollars = total.benefits / 1e6 - summary.benefits
            print(f"    {number}: {people:+.1f} thousand people, {dollars:+.2f}M")
            # USDA's two files differ by up to 0.8 percent in the benefits of these
            # years, and results say so. In the others only roundings differ.
            allowed = 0.01 if number in TWO_TOTALS else 0.0001
            check(
                f"{number} agrees with the summary",
                abs(people) < 0.5 and abs(dollars) < allowed * summary.benefits,
            )


async def check_tools() -> None:
    result = await snap.get_snap(None, "month")
    print(result.model_dump_json(indent=1))
    now = datetime.now(UTC)
    year, month = map(int, result.rows[0].period.split("-"))
    age = (now.year - year) * 12 + now.month - month
    check("the newest month is recent", age <= 6)
    old = await snap.get_snap(None, "fiscal_year", "2004", "2004")
    check("people in FY2004", old.rows[0].persons, 23_810_742)
    states = await snap.get_snap(["all states"])
    print([(r.place, r.persons) for r in states.rows[:5]])
    check("places", len(states.rows), 53)
    size = len(states.model_dump_json()) / 1024
    check("all states fit in an answer", size < 100 / 2)
    costs = await snap.get_costs(1969)
    check("years of costs", len(costs.rows) >= 57)
    check("cost in 1969", costs.rows[-1].total_costs, 250.5)
    print(costs.rows[0], costs.citation)
    share = await calc_per_person("fna", "snap/persons/New Mexico")
    print(share.figures, share.per_person_units)
    check("a share of the population", 0.05 < share.figures[-1].per_person < 0.4)


async def check_answers() -> None:
    result = await check_answer(
        "In fiscal 2004?",
        [
            CitedFigure(source="fna", series_id=s, period="FY2004", value=v, unit=u)
            for s, v, u in (
                ("snap/persons/United States", "23.8", "million people"),
                ("snap/persons/United States", "28.6", "million people"),
                ("snap-costs/total_costs", "27.1", "billion dollars"),
            )
        ],
    )
    check("confirmed", result.confirmed, [0, 2])
    check("caught", [p.check for p in result.problems], ["value"])


async def check_scripts() -> None:
    for language in SAVE:
        for arguments in (
            {"places": ["TX", "US"], "frequency": "month", "start": "2025-06"},
            {"places": ["CA"], "frequency": "month", "start": "2013-06", "end": "2015"},
            {"places": ["all states"], "start": "2019", "end": "2020"},
        ):
            rows = script_rows("fna_get_snap", arguments, language)
            tool = await snap.get_snap(**arguments)
            check(f"{language} rows", len(rows), len(tool.rows))
            theirs = {
                (r["place"], r["period"]): (
                    round(float(r["persons"])),
                    round(float(r["households"])),
                    round(float(r["benefits"])),
                )
                for r in rows
            }
            ours = {
                (r.place, r.period): (r.persons, r.households, r.benefits)
                for r in tool.rows
            }
            check(f"{language} {arguments} agrees", theirs == ours)
        rows = script_rows("fna_get_snap_costs", {"start_year": 1969}, language)
        costs = await snap.get_costs(1969)
        check(
            f"{language} costs agree",
            [float(r["total_costs"]) for r in rows],
            [r.total_costs for r in costs.rows],
        )


async def main() -> None:
    await check_files()
    await check_tools()
    await check_answers()
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
