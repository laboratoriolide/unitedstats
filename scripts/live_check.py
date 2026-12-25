"""Call BLS for real: the tools, then the scripts reproduce_code writes.

The unit tests only prove the code handles the replies we expect. This compares what
the tool, the Python script and the R script get from BLS, and exits with an error if
they differ. It also asks for a sample of the series built from codes, and runs
check_answer on figures whose verdict is known. It uses 8 of the 25 queries a day BLS
allows without a key.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bls import client
from unitedstats.bls.catalogue import (
    LOCAL,
    SECTORS,
    county_jobs_id,
    county_local_id,
    local_id,
    turnover_id,
    wages_id,
)
from unitedstats.bls.series import BY_ID
from unitedstats.calc.adjust import calc_per_person
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}


def script_values(ids: list[str], language: str) -> dict[str, float]:
    result = reproduce_code("bls_get_latest", {"series_ids": ids}, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language])
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv") as file:
            return {r["series_id"]: float(r["value"]) for r in csv.DictReader(file)}


# One of each kind that catalogue.py builds.
BUILT = [
    turnover_id("JO", "R"),
    turnover_id("OS", "L", industry="620000"),
    turnover_id("QU", "R", industry="923000"),
    turnover_id("HI", "R", place="48"),
    turnover_id("TS", "L", place="MW"),
    *(local_id(measure, "48") for measure in LOCAL),
    local_id("03", "06"),
    local_id("03", "72"),
    county_local_id("03", "48201"),
    county_local_id("06", "09110"),
    county_local_id("04", "72127"),
    wages_id("01", "00-0000"),
    *(wages_id(measure, "29-1141") for measure in ("01", "04", "08", "13", "15")),
    wages_id("13", "29-1141", "48"),
    wages_id("13", "29-1141", "72"),
    # No value, only a footnote: teachers are paid by the year.
    wages_id("08", "25-2021"),
]


# Jobs and wages by county: each measure, owner and industry group, and the places whose
# codes are special. Four more measures of Harris County, Texas, are in COUNTY_FIGURES.
COUNTIES = [
    *(county_jobs_id("1", "48201", s) for s in SECTORS),
    county_jobs_id("4", "09110"),
    county_jobs_id("1", "24510"),
    county_jobs_id("1", "72127"),
    county_jobs_id("1", "02063"),
    county_jobs_id("1", "11000"),
    county_jobs_id("4", "48000", "51013"),
    county_jobs_id("4", "US000"),
]
# BLS's yearly file for Harris County, read 2026-12-25: series, value and unit of 2024,
# except the yearly sum and averages, which are of 2025. BLS no longer revises them.
COUNTY_FIGURES = [
    (county_jobs_id("5", "48201"), "2024", "88,554", "dollars per year"),
    (county_jobs_id("1", "48201"), "2025", "2,458,604", "jobs"),
    (county_jobs_id("2", "48201"), "2025", "122,898", "establishments"),
    (county_jobs_id("3", "48201"), "2025", "224.9", "billion dollars"),
]


async def county_problems() -> list[str]:
    result = await client.get_series(COUNTIES)
    for series in result.series:
        newest = series.observations[0]
        print(series.series_id, newest.period, newest.value, series.title)
    returned = {series.series_id for series in result.series}
    problems = [f"no data for {s}" for s in COUNTIES if s not in returned]
    checked = await check_answer(
        "Annual pay in Harris County, Texas in 2024, and its jobs in 2025?",
        [
            CitedFigure(
                series_id=series_id,
                period=period,
                value=value,
                unit=unit,
                geography="Harris County, Texas",
            )
            for series_id, period, value, unit in COUNTY_FIGURES
        ],
    )
    print(checked.model_dump_json(indent=2))
    if len(checked.confirmed) != len(COUNTY_FIGURES):
        problems.append("check_answer did not confirm the figures of Harris County")
    per_person = await calc_per_person("bls", county_jobs_id("1", "48201"), ["2025-06"])
    print(per_person.place, per_person.figures)
    if per_person.place != "Harris County, Texas":
        problems.append("the jobs per person are of another place")
    return problems


async def check_answer_problems() -> list[str]:
    """Figures from the November 2026 releases that BLS will not revise: the
    unadjusted CPI is final, and the 60,000 was already superseded."""

    def figure(series_id: str, value: str | None, period: str, measure: str):
        return CitedFigure.model_validate(
            {
                "series_id": series_id,
                "value": value,
                "period": period,
                "measure": measure,
            }
        )

    yearly = "percent_change_12_months"
    result = await check_answer(
        "Prices in October and November 2026, and jobs added in September 2026?",
        [
            figure("CUUR0000SA0", "3.7", "2026-11", yearly),
            figure("CUUR0000SA0", None, "2026-10", yearly),
            figure("CUUR0000SA0", "3.0", "2026-11", yearly),
            figure("CUUR0000SA0", "3.6", "2026-10", yearly),
            figure("CES0000000001", "60,000", "2026-09", "change"),
        ],
    )
    print(result.model_dump_json(indent=2))
    wrong = [(p.figure, p.check) for p in result.problems]
    expected = [(2, "value"), (3, "not_published"), (4, "value")]
    if result.confirmed == [0, 1] and wrong == expected:
        return []
    return ["check_answer gave an unexpected verdict"]


def title_problems(newest: dict[str, float]) -> list[str]:
    """Titles on the wrong series, by what has to hold between their values."""
    participation = newest["Labor force participation rate, 16 years and over"]
    employed = newest["Employment-population ratio, 16 years and over"]
    unemployed = newest["Unemployment rate, 16 years and over"]
    problems = []
    # 61.8, 59.3 and 4.0 in November 2026. Each is rounded to a tenth.
    if abs(participation * (1 - unemployed / 100) - employed) > 0.15:
        problems.append("participation, employment and unemployment do not agree")
    # 5,365 and 1,567 thousand in October 2026. Only in the spring of 2020 did
    # employers lay off more people than they hired.
    if (
        newest["Hires, total nonfarm"]
        <= newest["Layoffs and discharges, total nonfarm"]
    ):
        problems.append("there are fewer hires than layoffs")
    return problems


async def main() -> None:
    ids = list(BY_ID)
    full = await client.get_series(ids)
    print("Warnings:", full.warnings)
    latest = await client.get_latest(ids)
    values = {}
    for series in latest.series:
        newest = series.observations[0]
        values[series.series_id] = newest.value
        print(series.series_id, newest.period, newest.value, series.title)
    problems = [f"no data for {s}" for s in ids if s not in values]
    problems += title_problems(
        {
            series.title: series.observations[0].value
            for series in latest.series
            # The CPI and the unemployment rate have the same title unadjusted.
            if BY_ID[series.series_id].seasonally_adjusted
        }
    )
    built = await client.get_series(BUILT)
    print("Warnings:", built.warnings)
    for series in built.series:
        newest = series.observations[0]
        periods = f"{series.observations[-1].period} to {newest.period}"
        print(series.series_id, periods, newest.value, series.title, end=" ")
        print("preliminary" if newest.preliminary else "", newest.footnotes)
    returned = {series.series_id for series in built.series}
    problems += [f"no data for {s}" for s in BUILT if s not in returned]
    problems += [
        f"the {language} script disagrees with the tool"
        for language in RUNNER
        if script_values(ids, language) != values
    ]
    problems += await check_answer_problems()
    problems += await county_problems()
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
