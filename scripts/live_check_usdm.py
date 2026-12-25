"""Call the Drought Monitor's data service for real: the tools, then the scripts.

Every map since 2000 is read for the nation, and the newest one for every state and
county. Some figures are compared with those that NOAA published. Exits with an error if
anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.usdm import client, constants, places, tools

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# The part of the lower 48 in drought, from NOAA's monthly reports, read 2026-12-25:
# ncei.noaa.gov/news/national-climate-202610 and national-climate-202611.
PUBLISHED = {
    "2026-09-29": ("59", "0"),
    "2026-11-03": ("44", "0"),
    "2026-12-01": ("37.8", "1"),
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


def nested(values: tuple[float, ...]) -> bool:
    """Each level holds the worse ones, and the first two add up to the whole."""
    levels = list(values[1:])
    whole = abs(values[0] + values[1] - 100) < 0.02
    return whole and levels == sorted(levels, reverse=True)


async def check_history() -> None:
    nations = [places.NATION, places.CONTIGUOUS]
    start, end = client.check_dates(constants.FIRST_MAP, None)
    (url,) = client.requests(nations, "area_percent", "or_worse", start, end)
    table = await client.load(url, "or_worse")
    lower = {row.day: row.values for row in table.rows if row.key == "CONUS"}
    days = sorted(lower)
    print(f"{len(days)} maps, {days[0]} to {days[-1]}")
    check("first map", days[0], constants.FIRST_MAP)
    weeks = {b - a for a, b in pairwise(days)}
    check("a map every week", weeks, {timedelta(days=7)})
    check("the newest map is recent", (client.today() - days[-1]).days <= 9)
    check("both areas", len(table.rows), 2 * len(days))
    check("levels nest", all(nested(row.values) for row in table.rows))
    for day, (text, digits) in PUBLISHED.items():
        got = lower[date.fromisoformat(day)][2]
        check(f"NOAA's figure for {day}", f"{got:.{digits}f}", text)


async def check_tools() -> date:
    result = await tools.usdm_get_drought()
    print(result.model_dump_json(indent=1))
    newest = date.fromisoformat(result.places[0].weeks[0].map_date)
    history = await tools.usdm_get_drought(
        ["lower 48"], start_date=constants.FIRST_MAP, frequency="year"
    )
    worst = max(history.places[0].weeks, key=lambda w: w.values["d1_or_worse"])
    print("worst week", worst)
    mixed = await tools.usdm_get_drought(["Harris County, Texas", "TX"])
    check("places", [p.place_id for p in mixed.places], ["48201", "TX"])
    states = await tools.usdm_rank_places(limit=52)
    check("states, D.C. and Puerto Rico", len(states.rows), 52)
    print("states with any drought", states.places_with_any, states.rows[0])
    counties = await tools.usdm_rank_places("county", limit=100)
    print("counties", counties.places_ranked, counties.places_with_any)
    check("counties", 3200 < counties.places_ranked < 3300)
    size = len(counties.model_dump_json()) / 1024
    check("the longest ranking fits in an answer", size < 100 / 2)
    return newest


async def check_answers(newest: date) -> None:
    figures = [
        CitedFigure(source="usdm", series_id=s, period="2026-12-01", value=v)
        for s, v in (
            ("area_percent/D1/lower 48", "37.8"),
            ("area_percent/D1/US", "37.8"),
            ("area_percent/D1-only/lower 48", "20.06"),
        )
    ]
    result = await check_answer(f"On December 1, 2026 and {newest}?", figures)
    check("confirmed", result.confirmed, [0, 2])
    check("caught", [p.check for p in result.problems if p.figure == 1], ["value"])


async def check_scripts() -> None:
    for language in SAVE:
        for arguments in (
            {"places": ["TX", "US", "48201"], "start_date": "2026-11-01"},
            {"places": ["lower 48"], "start_date": "2000-01-04", "frequency": "year"},
        ):
            rows = script_rows("usdm_get_drought", arguments, language)
            given = arguments | {
                "start_date": date.fromisoformat(arguments["start_date"])
            }
            tool = await tools.usdm_get_drought(**given)
            theirs = {
                (r["place"], r["map_date"], float(r["d1_or_worse"])) for r in rows
            }
            ours = {
                (
                    "Total" if p.place_id == "US" else p.place_id,
                    w.map_date,
                    w.values["d1_or_worse"],
                )
                for p in tool.places
                for w in p.weeks
            }
            check(f"{language} {arguments} agrees", theirs == ours)
        rows = script_rows("usdm_rank_places", {"level": "county"}, language)
        ranked = await tools.usdm_rank_places("county")
        check(
            f"{language} ranking agrees",
            [(r["place"], int(r["rank"])) for r in rows],
            [(r.place_id, r.rank) for r in ranked.rows],
        )


async def main() -> None:
    await check_history()
    newest = await check_tools()
    await check_answers(newest)
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
