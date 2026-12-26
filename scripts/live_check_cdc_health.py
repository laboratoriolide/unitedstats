"""Call data.cdc.gov for real for the health of adults, and run the scripts.

It compares the tools with figures CDC published elsewhere, checks that every measure
has figures, that no state comes twice and that PLACES has no newer release, and
compares what the Python and R scripts return with the tools. It exits with an error if
anything differs.
"""

import asyncio
import csv
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import get_args

from unitedstats.cdc import health_measures, health_tools
from unitedstats.core.http import get_json
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    ("cdc_get_state_health", {}),
    ("cdc_get_state_health", {"states": ["Texas", "Ohio"], "by": "race"}),
    (
        "cdc_get_state_health",
        {
            "measure": "high_blood_pressure",
            "states": ["United States"],
            "start": "2011",
        },
    ),
    ("cdc_get_state_health", {"measure": "depression", "rate_type": "Age-adjusted"}),
    ("cdc_get_county_health", {"geographies": ["United States", "48201", "48301"]}),
    (
        "cdc_get_county_health",
        {
            "geographies": ["all counties"],
            "measures": ["obesity", "diabetes"],
            "rank_by": "obesity",
        },
    ),
]
# CDC's obesity map, read 2026-12-25:
# cdc.gov/obesity/media/files/2026/09/2_2025-Obesity-by-state.csv
OBESITY_2025 = {
    "Alabama": 39.7,
    "Colorado": 25.7,
    "Texas": 36.1,
    "West Virginia": 37.4,
    "District of Columbia": 24.2,
}
# Morbidity and Mortality Weekly Report, 2023, volume 72, number 24:
# cdc.gov/mmwr/volumes/72/wr/mm7224a1.htm
DEPRESSION_2020 = {"Hawaii": 12.7, "Texas": 17.7, "West Virginia": 26.4}
CATALOG = "https://api.us.socrata.com/api/catalog/v1"
PAUSE = 1  # second, which the site's robots.txt asks for
problems: list[str] = []


def check(what: str, holds: bool) -> None:
    print("ok  " if holds else "FAIL", what)
    if not holds:
        problems.append(what)


async def published() -> None:
    for measure, year, figures in (
        ("obesity", "2025", OBESITY_2025),
        ("depression", "2020", DEPRESSION_2020),
    ):
        result = await health_tools.cdc_get_state_health(
            measure, list(figures), start=year, end=year
        )
        found = {row.state: row.percent for row in result.rows}
        for state, figure in figures.items():
            value = found.get(state)
            check(
                f"{measure} in {state}, {year}: {value}, published {figure}",
                value is not None and abs(value - figure) <= 0.0501,
            )
        await asyncio.sleep(PAUSE)


async def every_measure() -> None:
    for measure in get_args(health_measures.StateMeasure):
        # All the years are more rows than one answer may have. One download has them.
        early = await health_tools.cdc_get_state_health(measure, end="2019")
        late = await health_tools.cdc_get_state_health(measure, start="2020")
        rows = [*late.rows, *early.rows]
        keys = {(row.year, row.state) for row in rows}
        newest = max(row.year for row in rows)
        check(
            f"{measure}: {len(rows)} rows, {min(row.year for row in rows)} to {newest}",
            len(keys) == len(rows) and int(newest) >= health_measures.KNOWN_YEAR - 1,
        )
        check(
            f"{measure}: every percent is inside its interval",
            all(r.low <= r.percent <= r.high for r in rows if r.low is not None),
        )
        await asyncio.sleep(PAUSE)
    names = list(get_args(health_measures.CountyMeasure))
    for rate_type in get_args(health_measures.RateType):
        rows = (
            await health_tools.cdc_get_county_health(
                ["United States", "Harris County, Texas"], names, rate_type
            )
        ).rows
        check(
            f"{rate_type} county figures of every measure",
            len(rows) == 2 * len(names) and all(row.percent for row in rows),
        )
        await asyncio.sleep(PAUSE)


async def newest_release() -> None:
    query = {"domains": "data.cdc.gov", "q": "PLACES County Data", "limit": "50"}
    found = await get_json(CATALOG, query)
    names = [entry["resource"]["name"] for entry in found["results"]]
    years = [
        int(match[1])
        for name in names
        if (match := re.fullmatch(r"PLACES:.*County Data.* (\d{4}) release", name))
    ]
    print("PLACES county releases:", sorted(years))
    check(
        f"the {health_measures.RELEASE} release is the newest",
        max(years, default=0) == health_measures.RELEASE,
    )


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
    return math.isclose(float(text), value, rel_tol=1e-12)


async def scripts() -> None:
    for tool, arguments in CASES:
        rows = (await getattr(health_tools, tool)(**arguments)).rows
        wanted = [row.model_dump() for row in rows]
        # The county script has CDC's own names of the county and the state.
        own = {"county", "state"} if "county" in tool else set()
        for language in RUNNER:
            found = script_rows(tool, arguments, language)
            check(
                f"{language} script of {tool} {arguments}: {len(found)} rows",
                len(found) == len(wanted)
                and all(
                    same(text, tool_row[name])
                    for row, tool_row in zip(found, wanted, strict=True)
                    for name, text in row.items()
                    if name not in own
                ),
            )
            await asyncio.sleep(PAUSE)


async def main() -> None:
    for step in (published, every_measure, newest_release, scripts):
        await step()
    if problems:
        sys.exit("\n".join(["Problems:", *problems]))
    print("All good.")


asyncio.run(main())
