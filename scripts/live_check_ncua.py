"""Call NCUA's Call Report files for real: the tools, then the scripts.

The totals must be those of NCUA's Quarterly Credit Union Data Summary for the third
quarter of 2026, and of an older one for 2008. Exits with an error if anything differs.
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
from unitedstats.ncua import units
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# https://ncua.gov/files/publications/analysis/quarterly-data-summary-2026-Q3.pdf and
# .../quarterly-data-summary-2018-Q4.pdf: credit unions, then assets, loans and deposits
# in billions of dollars. Later summaries revised the assets of 2008 by 0.3 percent.
PUBLISHED = {
    "2026-Q3": (4186, 2511.2, 1799.7, 2135.2),
    "2025-Q4": (4287, 2433.0, 1721.1, 2067.5),
    "2008-Q4": (7806, 811.0, 566.0, 681.1),
}
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got)
    if got != expected:
        problems.append(f"{label}: got {got}, expected {expected}")


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    result = reproduce_code(tool, arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


async def check_totals() -> None:
    for quarter, (number, *amounts) in PUBLISHED.items():
        row = (await units.get_totals(None, "quarter", quarter, quarter)).rows[0]
        check(f"credit unions in {quarter}", row.credit_unions, number)
        allowed = 0.004 if quarter == "2008-Q4" else 0.0001
        ours = [row.assets, row.loans, row.shares_and_deposits]
        for name, mine, theirs in zip(
            ("assets", "loans", "deposits"), ours, amounts, strict=True
        ):
            gap = abs(mine / 1e9 / theirs - 1)
            check(f"{name} in {quarter} ({mine / 1e9:.1f})", gap < allowed)
    started = time.monotonic()
    result = await units.get_totals()
    print(f"the last quarters in {time.monotonic() - started:.1f} seconds")
    print(result.model_dump_json(indent=1))
    year, quarter = map(int, result.rows[0].quarter.split("-Q"))
    now = datetime.now(UTC)
    age = (now.year - year) * 12 + now.month - quarter * 3
    check("the newest quarter is recent", age <= 7)


async def check_states() -> None:
    result = await units.get_totals(["all states"])
    nation = (await units.get_totals(end=result.rows[0].quarter)).rows[0]
    check("places", len(result.rows), 54)
    for field in ("credit_unions", "members", "assets", "net_income_year_to_date"):
        total = sum(getattr(row, field) for row in result.rows)
        check(f"{field} of the states add up", total, getattr(nation, field))
    size = len(result.model_dump_json()) / 1024
    check(f"all states fit in an answer ({size:.0f} KB)", size < 100)
    share = await calc_per_person("ncua", "members/Washington")
    print(share.figures, share.per_person_units)


async def check_search() -> None:
    largest = await units.search(limit=5)
    print([(one.charter, one.name, one.assets) for one in largest.credit_unions])
    check("the largest one", largest.credit_unions[0].charter, 5536)
    for name, charter in (("PenFed", 227), ("BECU", 62604), ("Golden 1", 61650)):
        found = await units.search(name)
        check(name, found.credit_unions[0].charter, charter)


async def check_answers() -> None:
    result = await check_answer(
        "How big were credit unions in the third quarter of 2026?",
        [
            CitedFigure(source="ncua", series_id=s, period="2026-Q3", value=v, unit=u)
            for s, v, u in (
                ("assets/United States", "2.51", "trillion dollars"),
                ("net_income_annual_rate/United States", "21.6", "billion dollars"),
                ("loans/United States", "1.70", "trillion dollars"),
            )
        ],
    )
    check("confirmed", result.confirmed, [0, 1])
    check("caught", [p.check for p in result.problems], ["value"])


async def check_scripts() -> None:
    for language in SAVE:
        for arguments in (
            {"places": ["US", "DC", "VA"], "start": "2022-Q1", "end": "2022-Q2"},
            {"start": "2013-Q2", "end": "2013-Q2"},
        ):
            rows = script_rows("ncua_get_credit_union_totals", arguments, language)
            theirs = [
                {
                    k: v if k in ("place", "quarter") else round(float(v))
                    for k, v in r.items()
                }
                for r in rows
            ]
            ours = [
                {k: v for k, v in row.model_dump().items() if k in rows[0]}
                for row in (await units.get_totals(**arguments)).rows
            ]
            check(f"{language} {arguments} agrees", theirs == ours)


async def main() -> None:
    await check_totals()
    await check_states()
    await check_search()
    await check_answers()
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
