"""Call the NAEP Data Service for real: the tools, then the scripts.

The figures are compared with those printed in NCES's state reports for 2024. Exits with
an error if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.nces.client import samples_of
from unitedstats.nces.constants import SCALES
from unitedstats.nces.scores import compare_states, get_scores
from unitedstats.reproduce.tools import reproduce_code

# nces.ed.gov/nationsreportcard/subject/publications/stt2024/pdf/, read 2026-12-25:
# 2024220KY4.pdf, 2024220MT4.pdf and 2024219CA8.pdf. Subject, grade, place, measure, then
# what is printed for each year.
PRINTED = [
    ("reading", 4, "Kentucky", "average_score", {2024: 218, 2022: 217, 1998: 218}),
    ("reading", 4, "Kentucky", "at_or_above_proficient", {2024: 33, 2022: 31}),
    ("reading", 4, "Montana", "average_score", {2024: 217, 2022: 219, 1998: 225}),
    ("reading", 4, "National public", "average_score", {2024: 214}),
    (
        "mathematics",
        8,
        "California",
        "average_score",
        {2024: 269, 2022: 270, 2000: 260},
    ),
    (
        "mathematics",
        8,
        "California",
        "at_or_above_proficient",
        {2024: 25, 2022: 23, 2000: 17},
    ),
    (
        "mathematics",
        8,
        "California",
        "at_or_above_basic",
        {2024: 54, 2022: 56, 2000: 50},
    ),
    ("mathematics", 8, "National public", "average_score", {2024: 272}),
]
# From the same reports: subject, grade, place, first year, 2024 against it.
CHANGES = [
    ("reading", 4, "Kentucky", 2022, "not significantly different"),
    ("reading", 4, "Montana", 1998, "lower"),
    ("mathematics", 8, "California", 2022, "not significantly different"),
    ("mathematics", 8, "California", 2000, "higher"),
]
# And how many places score lower, higher or the same as the state, and how the state
# stands against the nation.
STATES = [
    ("reading", 4, "Kentucky", (16, 2, 33), "higher"),
    ("mathematics", 8, "California", (6, 26, 19), "lower"),
]
SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got, flush=True)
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


async def check_years() -> None:
    for (subject, grade), scale in SCALES.items():
        started = time.monotonic()
        samples = await samples_of(subject, grade)
        # The service refuses the whole request if one of the years had no test.
        result = await get_scores(subject, grade)
        print(f"{subject} {grade}: {time.monotonic() - started:.1f} seconds")
        check(f"{subject} {grade} has every test", len(result.rows), len(samples))
        if samples != scale.samples:
            print(f"    newer than constants.py: {samples[-1]}")


async def check_printed() -> None:
    for subject, grade, place, measure, printed in PRINTED:
        result = await get_scores(subject, grade, [place], measure, end_year=2024)
        ours = {r.year: r.published_as for r in result.rows if r.accommodations}
        got = {year: ours[year] for year in printed}
        check(f"{subject} {grade} {place} {measure}", got, printed)
    for subject, grade, place, first, verdict in CHANGES:
        result = await get_scores(
            subject, grade, [place], end_year=2024, compare_year=first
        )
        check(f"{place} since {first}", result.changes[0].verdict, verdict)
    for subject, grade, place, counts, verdict in STATES:
        nation = await compare_states(subject, grade, year=2024)
        size = len(nation.model_dump_json()) / 1024
        check(f"all states fit in an answer ({size:.0f} KB)", size < 50)
        row = next(r for r in nation.rows if r.place == place)
        check(f"{place} against the nation", row.verdict, verdict)
        others = await compare_states(subject, grade, year=2024, compare_with=place)
        got = (others.lower, others.higher, others.not_different)
        check(f"places against {place}", got, counts)


async def check_answers() -> None:
    result = await check_answer(
        "Did reading scores fall in Montana?",
        [
            CitedFigure(source="nces", series_id=s, period="2024", value=v, unit=u)
            for s, v, u in (
                ("scores/reading/4/average_score/Montana", "217", "points"),
                ("scores/reading/4/average_score/Montana", "219", "points"),
                ("scores/reading/4/at_or_above_proficient/Montana", "32", "percent"),
                ("change/reading/4/average_score/1998/Montana", "-8", "points"),
            )
        ],
    )
    check("confirmed", result.confirmed, [0, 2, 3])
    check("caught", [p.check for p in result.problems], ["value"])


async def check_scripts() -> None:
    chosen = {"subject": "mathematics", "grade": 8}
    trend = chosen | {"places": ["CA", "US"], "compare_year": 2000}
    ranking = chosen | {"compare_with": "CA", "change_since": 2019}
    scores = await get_scores(**trend)
    states = await compare_states(**ranking)
    for language in SAVE:
        rows = script_rows("nces_get_test_scores", trend, language)
        theirs = sorted((int(r["year"]), round(float(r["value"]), 2)) for r in rows)
        ours = sorted((r.year, r.value) for r in scores.rows)
        check(f"{language} scores agree", theirs == ours)
        rows = script_rows("nces_compare_states", ranking, language)
        check(
            f"{language} states agree",
            [
                (round(float(r["value"]), 2), r["verdict"], r["change_verdict"])
                for r in rows
                if r["verdict"] in ("HIGHER", "LOWER")
            ],
            [
                (
                    r.value,
                    r.verdict.upper(),
                    {"higher": "HIGHER", "lower": "LOWER"}.get(
                        r.change_verdict, "EQUAL"
                    ),
                )
                for r in states.rows
                if r.verdict in ("higher", "lower")
            ],
        )


async def main() -> None:
    await check_years()
    await check_printed()
    await check_answers()
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
