"""Call BJS's crime tables for real: the tools, then the scripts.

Every report is read. Years that two reports share must agree, and the figures must
match those BJS gives elsewhere: the pages of its reports, and its report that compares
the survey with the crimes known to police. Exits with an error if anything differs, or
if a report newer than those in unitedstats/bjs/constants.py is out.
"""

import asyncio
import csv
import io
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bjs import victims
from unitedstats.bjs.constants import (
    EDITIONS,
    FIRST_EDITION,
    HEADINGS,
    LAST_EARLIER,
    NEWEST,
    NEXT_FILE,
    SITE,
)
from unitedstats.core.errors import NotFound
from unitedstats.core.http import get_file
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE, fileEncoding = "UTF-8")\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# "The Nation's Two Crime Measures, 2015-2024", published apart in March 2026.
OTHER_REPORT = f"{SITE}/document/ntcm1524.zip"
# What the pages of two reports say in words.
PAGES = {
    2024: ("23.3 violent victimizations per 1,000", "11.2 per 1,000 persons"),
    2025: (
        "a rate of 25.7 victimizations per 1,000",
        "138.0 per 1,000 households in 2024 to 111.2 per 1,000",
        "9.9 per 1,000 persons age 12 or older in 2024 to 7.4",
    ),
}
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got)
    if got != expected:
        problems.append(f"{label}: got {got}, expected {expected}")


async def check_reports() -> None:
    try:
        await get_file(NEXT_FILE)
    except NotFound:
        print("ok   no newer report")
    else:
        check("a new report is out: add it to EDITIONS", NEXT_FILE, None)
    shared: dict[tuple[str, str, int], float | None] = {}
    for year in range(FIRST_EDITION, LAST_EARLIER + 1):
        for measure in ("rate", "number", "percent_reported"):
            result = await victims.get_victimization(None, measure, year)
            span = 2 if measure == "percent_reported" else 5
            check(f"{year} {measure} rows", len(result.rows), 18 * span)
            check(
                f"{year} {measure} errors", all(r.standard_error for r in result.rows)
            )
            for row in result.rows:
                key = (measure, row.crime, row.year)
                if shared.setdefault(key, row.value) != row.value:
                    check(f"{key} in the report for {year}", row.value, shared[key])
        for by, rows in {**dict.fromkeys(HEADINGS, 0), "residence": 18}.items():
            groups = await victims.get_by_group(by, year)
            check(f"{year} {by}", len(groups.rows) >= (rows or 12))


def _text(page: bytes) -> str:
    return " ".join(page.decode("utf-8").replace("&nbsp;", " ").split())


async def check_other_pages() -> None:
    for year, phrases in PAGES.items():
        text = _text((await get_file(EDITIONS[year].page, page=True)).content)
        for phrase in phrases:
            check(f"the page for {year} says {phrase!r}", phrase in text)
    new = await victims.get_victimization(None, "rate", None)
    print(new.model_dump_json(indent=1)[:3000])
    values = {(r.crime, r.year): r.value for r in new.rows}
    check("violent crime", values["Total violent crime", NEWEST], 25.7)
    check("property crime", values["Total property crime", NEWEST], 111.2)
    check("property crime in 2024", values["Total property crime", 2024], 138.0)
    check("serious", values["Violent crime excluding simple assault", NEWEST], 7.4)
    trend = await victims.get_trend(None, None)
    check("years of the trend", len(trend.rows), 2 * (LAST_EARLIER - 1993 + 1))
    check("violent crime in 2024", [r.value for r in trend.rows[:2]], [23.3, 11.2])
    check(
        "only 2006 is missing", {r.year for r in trend.rows if r.value is None}, {2006}
    )

    archive = zipfile.ZipFile(io.BytesIO((await get_file(OTHER_REPORT)).content))
    for name, crime in (
        ("ntcm1524f01.csv", "Violent crime excluding simple assault"),
        ("ntcm1524f02.csv", "Total property crime"),
    ):
        member = next(m for m in archive.namelist() if m.endswith(name))
        theirs = {
            int(row[0]): float(row[1])
            for row in csv.reader(io.StringIO(archive.read(member).decode("cp1252")))
            if row[0].isdigit() and int(row[0]) >= 2017
        }
        ours = {}
        for year in (FIRST_EDITION, LAST_EARLIER):
            result = await victims.get_victimization([crime], "rate", year)
            ours |= {row.year: row.value for row in result.rows}
        check(f"{crime} in {name}", dict(sorted(ours.items())), theirs)


async def check_answers() -> None:
    result = await check_answer(
        "In 2024 and 2025?",
        [
            CitedFigure(source="bjs", series_id=s, period=p, value=v, unit=u)
            for s, p, v, u in (
                ("redesigned/number/Total violent crime", "2025", "7.5", "million"),
                ("victimization/rate/Total violent crime", "2024", "28.7", None),
                ("victimization/percent_reported/Robbery", "2024", "73.4", "percent"),
                ("violent-crime/reported", "2024", "11.2", None),
                (
                    "victimization-by/residence/Total property crime/Rural",
                    "2024",
                    "48.3",
                    None,
                ),
            )
        ],
    )
    check("confirmed", result.confirmed, [0, 2, 3, 4])
    check("caught", [p.check for p in result.problems], ["value"])


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    result = reproduce_code(tool, arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


async def check_scripts() -> None:
    trend = (await victims.get_trend(2007, None)).rows
    cases = [
        ("bjs_get_violent_crime_trend", {"start_year": 2007}, trend),
        (
            "bjs_get_victimization",
            {},
            (await victims.get_victimization(None, "rate", None)).rows,
        ),
        (
            "bjs_get_victimization",
            {"measure": "number", "report_year": 2021},
            (await victims.get_victimization(None, "number", 2021)).rows,
        ),
        (
            "bjs_get_victimization_by_group",
            {"by": "household_income"},
            (await victims.get_by_group("household_income", None)).rows,
        ),
    ]
    for language in SAVE:
        for tool, arguments, rows in cases:
            theirs = sorted(
                (int(r["year"]), float(r["value"]), float(r["standard_error"]))
                for r in script_rows(tool, arguments, language)
            )
            ours = sorted((r.year, r.value, r.standard_error) for r in rows)
            check(f"{language} {tool} {arguments} agrees", theirs == ours)


async def main() -> None:
    await check_reports()
    await check_other_pages()
    await check_answers()
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
