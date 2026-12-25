"""Read NOAA's real files: the tools, then the scripts reproduce_code writes.

It compares the tools with the figures NOAA printed in its report for November 2026,
checks that every county has a name, and compares what the Python and R scripts return
with the tools. It exits with an error if anything differs.
"""

import asyncio
import csv
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from unitedstats.core import cache
from unitedstats.noaa import client, tools
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    ("noaa_get_climate", {"places": ["US", "TX", "AK", "HI"], "start_year": 2016}),
    ("noaa_get_climate", {"places": ["US", "CA"], "span": "winter", "end_year": 1990}),
    ("noaa_get_climate", {"places": ["48201", "DC", "Ohio"], "span": "year"}),
    (
        "noaa_get_climate",
        {"places": ["AZ", "06037"], "measure": "precipitation", "month": 7},
    ),
    ("noaa_rank_places", {"measure": "minimum_temperature", "limit": 50}),
    ("noaa_rank_places", {"level": "county", "span": "summer", "limit": 100}),
    (
        "noaa_rank_places",
        {
            "level": "county",
            "state": "CA",
            "measure": "precipitation",
            "month": 7,
            "year": 2025,
            "rank_by": "percent_of_normal",
            "limit": 58,
        },
    ),
]
TEMPERATURE, RAIN = "average_temperature", "precipitation"
# ncei.noaa.gov/news/national-climate-202611, read 2026-12-24: value, departure and
# rank from the warmest or wettest. None is a rank the report does not give.
REPORT = [
    ("US", TEMPERATURE, "month", 46.7, 5.0, 5),
    ("US", RAIN, "month", 2.47, 0.24, None),
    ("US", TEMPERATURE, "fall", 58.3, 4.7, 1),
    ("US", RAIN, "fall", 7.58, 0.70, None),
    ("AK", TEMPERATURE, "month", 21.1, 9.4, 4),
    ("AK", RAIN, "month", 2.63, -0.76, None),
    ("AK", TEMPERATURE, "fall", 31.3, 5.4, 5),
    ("AK", RAIN, "fall", 12.93, 0.58, None),
    ("HI", TEMPERATURE, "month", 66.6, 0.1, None),
    ("HI", RAIN, "month", 5.09, -1.38, None),
    ("HI", TEMPERATURE, "fall", 68.9, 0.9, 5),
    ("HI", RAIN, "fall", 24.57, None, 2),
    ("Northeast region", TEMPERATURE, "month", 44.5, None, 1),
    ("Southwest region", RAIN, "fall", 7.77, None, 1),
]
problems: list[str] = []


def expect(what: str, found: float, wanted: float | None, tolerance: float) -> None:
    if wanted is None:
        return
    print(f"{what}: {found} (NOAA printed {wanted})")
    if abs(found - wanted) > tolerance:
        problems.append(f"{what} is {found}, not {wanted}")


async def report() -> None:
    newest = (await tools.noaa_get_climate(["US"])).places[0].observations[0]
    if newest.period != "2026-11":
        # Later files revise November, so the report no longer applies.
        print(f"The files are at {newest.period}: the report is not compared.")
        return
    for place, measure, span, value, departure, rank in REPORT:
        month = 11 if span == "month" else None
        result = await tools.noaa_get_climate([place], measure, span, month)
        found = result.places[0].observations[0]
        what = f"{place} {measure} {span}"
        # The report prints one decimal for temperature and two for precipitation.
        tolerance = 0.0501 if measure == TEMPERATURE else 0.0001
        expect(what, found.value, value, tolerance)
        expect(f"{what}, departure", found.departure, departure, tolerance)
        expect(f"{what}, rank", found.rank_highest, rank, 0)
    # The report counts states: 21 with a record fall and 8 with a record November.
    for span, month, wanted in [("fall", None, 21), ("month", 11, 8)]:
        ranking = await tools.noaa_rank_places(span=span, month=month)
        expect(f"States at a record, {span}", ranking.places_at_record_high, wanted, 0)
    hawaii = await tools.noaa_get_climate(["HI"], RAIN, "fall")
    percent = hawaii.places[0].observations[0].percent_of_normal
    expect("HI fall, percent of normal", percent or 0, 153.6, 0.0501)


async def counties() -> None:
    start = time.monotonic()
    file = await client.load(TEMPERATURE, True)
    size = cache.approximate_size(file) / 1024**2
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(
        f"County file: {time.monotonic() - start:.1f} s, {size:.0f} MB kept, "
        f"{peak:.0f} MB at most, {len(file.series)} counties"
    )
    named = {p.code for p in await client.load_counties()}
    print("Named by Census, not in NOAA's file:", sorted(named - set(file.series)))
    if unnamed := sorted(set(file.series) - named):
        problems.append(f"counties without a name: {unnamed}")
    start = time.monotonic()
    ranking = await tools.noaa_rank_places("county", span="year", year=2025)
    print(
        f"County ranking: {time.monotonic() - start:.1f} s, 2025: "
        f"{ranking.places_at_record_high} of {ranking.places_ranked} at a record high",
        *ranking.rows[:3],
        sep="\n",
    )


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    code = reproduce_code(tool, arguments, language).scripts[0].code
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(code + SAVE[language])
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
    return abs(float(text) - value) < 1e-6


async def scripts() -> None:
    for tool, arguments in CASES:
        result = await getattr(tools, tool)(**arguments)
        if hasattr(result, "rows"):
            wanted = [r.model_dump(exclude={"name", "tied"}) for r in result.rows]
        else:
            wanted = [
                {"place_id": p.place_id, **o.model_dump(exclude={"tied"})}
                for p in sorted(result.places, key=lambda p: p.place_id)
                for o in p.observations
            ]
        if result.measure != RAIN:
            for row in wanted:
                del row["percent_of_normal"]
        for language in RUNNER:
            start = time.monotonic()
            rows = script_rows(tool, arguments, language)
            print(
                f"{tool} {arguments} {language}: {len(rows)} rows, "
                f"{time.monotonic() - start:.0f} s"
            )
            if len(rows) != len(wanted):
                problems.append(f"{language} {tool} {arguments}: {len(rows)} rows")
                continue
            for row, expected in zip(rows, wanted, strict=True):
                if off := [n for n, v in expected.items() if not same(row[n], v)]:
                    problems.append(f"{language} {tool} {arguments}: {off} in {row}")
                    break


async def main() -> None:
    await report()
    await counties()
    await scripts()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
