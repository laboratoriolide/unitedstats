"""Call EPA's air quality files for real: the tools, then the scripts.

The yearly figures of every metro area must agree with EPA's separate file of daily
indexes. Exits with an error if anything differs.
"""

import asyncio
import csv
import io
import subprocess
import sys
import tempfile
import zipfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core.http import get_file
from unitedstats.epa import air, files
from unitedstats.epa.constants import FIRST_YEAR, FOLDER, Level
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE, na = "")\n',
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
        path.write_text(result.scripts[0].code + SAVE[language], encoding="utf-8")
        subprocess.run(
            [RUNNER[language], str(path)], cwd=folder, check=True, capture_output=True
        )
        out = Path(folder) / "out.csv"
        with open(out, encoding="utf-8", errors="replace") as file:
            return list(csv.DictReader(file))


async def check_files() -> int:
    levels: tuple[Level, ...] = ("metro", "county")
    for level in levels:
        listing = await files.load_list(level)
        years = sorted(listing.dates)
        check(
            f"{level}: no year missing", years, list(range(FIRST_YEAR, years[-1] + 1))
        )
    newest = listing.newest_complete
    print("newest full year", newest, "newest file", listing.dates[max(listing.dates)])
    check("the newest full year is recent", datetime.now(UTC).year - newest <= 2)

    # EPA's file of daily indexes, added up here, against its file of the year.
    areas = (await files.load_years("metro", [newest]))[newest].areas
    daily = await get_file(f"{FOLDER}/daily_aqi_by_cbsa_{newest}.zip")
    days: dict[str, list[int]] = defaultdict(list)
    archive = zipfile.ZipFile(io.BytesIO(daily.content))
    with archive, archive.open(archive.namelist()[0]) as file:
        for row in csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig")):
            days[row["CBSA Code"]].append(int(row["AQI"]))
    check("metro areas", len(areas), len(days))
    differ = [
        area.label
        for area in areas
        if (found := days[area.code or ""])
        and (
            len(found),
            sum(d <= 50 for d in found),
            sum(d > 100 for d in found),
            max(found),
        )
        != (
            area.numbers["days_with_aqi"],
            area.numbers["good_days"],
            air.days_over_100(area),
            area.numbers["max_aqi"],
        )
    ]
    check("metro areas that differ from the daily file", differ, [])
    counties = (await files.load_years("county", [newest]))[newest].areas
    check("counties", 900 < len(counties) < 1200)
    for level, group in (("metro", areas), ("county", counties)):
        lost = [
            area.label
            for area in group
            if [a.label for a in air.find(air.read_place(area.label), group)]
            != [area.label]
        ]
        check(f"{level}: names that do not find their own place", lost, [])
    return newest


async def check_tools(newest: int) -> None:
    result = await air.get_air_quality(["Los Angeles, CA"], 2024, 2024)
    print(result.model_dump_json(indent=1))
    check("the worst day of Los Angeles in 2024", result.rows[0].max_aqi, 230)
    worst = await air.rank_air_quality(limit=100)
    check("a full ranking fits in an answer", len(worst.model_dump_json()) < 90 * 1024)
    for measure, order in (("days_over_100", "worst"), ("percent_good", "best")):
        ranking = await air.rank_air_quality(measure=measure, order=order)
        print(
            f"{measure} {order}, {ranking.places_ranked} ranked, "
            f"{ranking.places_left_out} left out:",
            [(r.rank, r.place, r.days_over_100, r.percent_good) for r in ranking.rows],
        )
    figures = [("99999", "value"), (str(worst.rows[0].days_over_100), None)]
    answer = await check_answer(
        "Which metro area had most days over 100?",
        [
            CitedFigure(
                source="epa",
                series_id=f"aqi/days_over_100/{worst.rows[0].place}",
                period=str(newest),
                value=value,
                unit="days",
            )
            for value, _ in figures
        ],
    )
    check("confirmed", answer.confirmed, [1])
    check("caught", [p.check for p in answer.problems], ["value"])


async def check_scripts() -> None:
    for language in SAVE:
        for arguments in (
            {"places": ["Houston, TX", "Harris County, Texas"], "start_year": 2023},
            {"places": ["Cañon City, CO", "Mayaguez Municipio, PR"], "end_year": 2025},
        ):
            rows = script_rows("epa_get_air_quality", arguments, language)
            tool = await air.get_air_quality(**arguments)
            theirs = sorted(_values(row) for row in rows)
            ours = sorted(_values(row.model_dump()) for row in tool.rows)
            check(f"{language} {arguments} agrees", theirs == ours and len(ours) > 3)
        for arguments in (
            {"limit": 50},
            {"level": "county", "measure": "median_aqi", "order": "best", "limit": 40},
            {"state": "TX", "measure": "percent_good", "year": 2020},
        ):
            rows = script_rows("epa_rank_air_quality", arguments, language)
            ranking = await air.rank_air_quality(**arguments)
            # A tie at the end of the list can be cut in another place.
            by = arguments.get("measure", "days_over_100")
            theirs = [(int(row["rank"]), float(row[by])) for row in rows]
            ours = [(r.rank, float(getattr(r, by))) for r in ranking.rows]
            check(f"{language} {arguments} agrees", theirs == ours)


def _values(row: dict) -> tuple[float, ...]:
    columns = ("year", "days_with_aqi", "good_days", "days_over_100", "median_aqi")
    return tuple(float(row[c]) for c in (*columns, "max_aqi"))


async def main() -> None:
    newest = await check_files()
    await check_tools(newest)
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
