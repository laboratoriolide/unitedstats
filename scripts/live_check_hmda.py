"""Call the HMDA Data Browser API for real: the tool, then the scripts.

States must add up to the nation, groups to their total, and the figures must agree with
the CFPB's own reports. Exits with an error if anything differs. It makes about 75 small
requests, no more than four at once.
"""

import asyncio
import csv
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core.http import get_json
from unitedstats.hmda import client
from unitedstats.hmda.client import get_home_loans
from unitedstats.hmda.constants import GROUPS
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# Loans made for home purchases and for both kinds of refinancing, in thousands: tables
# 1A and 1B of "2023 Mortgage Market Activity and Trends". Files corrected since then
# have up to 1 percent more.
REPORT = "cfpb_2023-mortgage-market-activity-and-trends_2024-12.pdf"
PURCHASES = {2018: 4345, 2019: 4513, 2020: 4904, 2021: 5364, 2022: 4366, 2023: 3449}
REFINANCED = {2022: 2630, 2023: 1084}
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got)
    if got != expected:
        problems.append(f"{label}: got {got}, expected {expected}")


async def check_report() -> None:
    result = await get_home_loans(None, "loan_purpose", 2018, 2023)
    made = {(row.year, row.group): row.originated for row in result.rows}
    for year, thousands in PURCHASES.items():
        ratio = made[year, "Home purchase"] / 1000 / thousands
        check(f"purchases of {year} against {REPORT}: {ratio:.4f}", 1 <= ratio < 1.01)
    for year, thousands in REFINANCED.items():
        both = ("Refinancing without cash out", "Cash-out refinancing")
        ratio = sum(made[year, kind] for kind in both) / 1000 / thousands
        check(f"refinancing of {year} against it: {ratio:.4f}", 0.999 < ratio < 1.01)


async def check_tool() -> None:
    newest = await get_home_loans(None, None, None, None)
    print(newest.model_dump_json(indent=1))
    year = newest.rows[0].year
    nation = (await get_home_loans(None, None, 2024, 2024)).rows[0]
    check("applications of 2024", 10_700_000 < nation.applications < 10_900_000)
    for by in GROUPS:
        rows = (await get_home_loans(None, by, 2024, 2024)).rows
        for field in ("applications", "originated", "denied", "originated_amount"):
            total = sum(getattr(row, field) for row in rows)
            check(f"{field} by {by}", total == getattr(nation, field))
    started = time.monotonic()
    states = await get_home_loans(["all states"], None, 2024, 2024)
    print(f"all states in {time.monotonic() - started:.1f} seconds")
    check("states", len(states.rows), 51)
    size = len(states.model_dump_json()) / 1024
    check(f"their answer has {size:.0f} KB", size < 50)
    # The rest is in territories, or has no state in the report.
    share = sum(row.applications for row in states.rows) / nation.applications
    check(f"states have {share:.4f} of the applications", 0.97 < share <= 1)
    places = ["Harris County, Texas", "metro 26420", "PR", "metro 31080", "09001"]
    local = await get_home_loans(places, None, 2024, 2024)
    check("local places", len(local.rows), 3)
    check("empty places are named", "no data, not a zero" in " ".join(local.warnings))
    print("newest year", year)


async def check_answers() -> None:
    result = await check_answer(
        "How many mortgages were denied in 2022?",
        [
            CitedFigure(source="hmda", series_id=s, period="2022", value=v, unit=u)
            for s, v, u in (
                ("originated/United States", "8.4", "million loans"),
                ("originated/United States", "9.4", "million loans"),
                ("applications/United States", "14.3", "million"),
            )
        ],
    )
    check("confirmed", result.confirmed, [0, 2])
    check("caught", [p.check for p in result.problems], ["value"])


def script_rows(arguments: dict, replies: list[str], language: str) -> list[dict]:
    """The site refuses the scripts, so the replies are saved for them, as a person would."""
    script = reproduce_code("hmda_get_home_loans", arguments, language).scripts[0]
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        raw = folder / "data/raw/hmda_get_home_loans"
        raw.mkdir(parents=True)
        files = re.findall(r'"([\w-]+\.json)"', script.code)
        for file, reply in zip(files, replies, strict=True):
            (raw / file).write_text(reply, encoding="utf-8")
        path = folder / "script"
        path.write_text(script.code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(folder / "out.csv", encoding="utf-8") as out:
            return list(csv.DictReader(out))


async def check_scripts() -> None:
    arguments = {"places": ["TX", "US"], "by": "race", "start_year": 2024}
    arguments |= {"end_year": 2024}
    ours = (await get_home_loans(["TX", "US"], "race", 2024, 2024)).rows
    requests = client.resolve(["TX", "US"], "race", 2024, 2024)
    replies = [json.dumps(await get_json(r.endpoint, r.params)) for r in requests]
    for language in RUNNER:
        rows = script_rows(arguments, replies, language)
        theirs = {(r["place"], r["group"], int(r["denied"])) for r in rows}
        check(
            f"{language} agrees", theirs == {(r.place, r.group, r.denied) for r in ours}
        )


async def main() -> None:
    await check_report()
    await check_tool()
    await check_answers()
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
