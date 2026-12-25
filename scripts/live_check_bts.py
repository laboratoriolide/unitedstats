"""Call the transport data of BTS for real: the tool, check_answer, then the scripts.

Figures that no longer change must be the ones the agencies publish, and the two datasets
must agree with each other. Exits with an error if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.bts.client import fetch
from unitedstats.bts.constants import INDEX, SERIES, STATISTICS
from unitedstats.bts.transport import get_transport
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE, na = "")\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
DEATHS = "safety_highway_fatalities"
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got)
    if got != expected:
        problems.append(f"{label}: got {got}, expected {expected}")


def script_rows(arguments: dict, language: str) -> list[tuple]:
    result = reproduce_code("bts_get_transport", arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return [
                (r["series"], r["period"], float(r["value"]) if r["value"] else None)
                for r in csv.DictReader(file)
            ]


async def check_data() -> None:
    index, statistics = await fetch(INDEX), await fetch(STATISTICS)
    for table in (index, statistics):
        print(table.updated, len(table.months), "months", table.provenance.url)
        check("months listed twice with other values", table.conflicts, {})
    for month, row in index.months.items():
        if "enplane" in row:
            parts = row["enplane_d"] + row["enplane_i"]
            if abs(parts - row["enplane"]) > 2:
                check(f"{month} domestic and international", parts, row["enplane"])
    # NHTSA's quarter is empty. Once BTS fills it, the warning about it can go.
    print("deaths of 2025-Q2:", statistics.months["2025-04"].get(DEATHS))


async def check_tool() -> None:
    result = await get_transport(list(SERIES))
    for series in result.series:
        last = series.observations[-1]
        print(f"    {series.series}: {last.period} {last.value} {series.units}")
    print("\n".join(result.citations + result.warnings))
    check("nothing has stopped", "stopped updating" in " ".join(result.warnings), False)
    whole = await get_transport(["traffic_deaths"], "2021", "2024", yearly=True)
    # NHTSA, DOT HS 813 875. The file for 2024 is not final yet.
    check(
        "deaths of 2021 to 2023",
        [o.value for o in whole.series[0].observations][:3],
        [43230, 42721, 41025],
    )
    everything = await get_transport(["air_passengers", "vehicle_miles"], "2000")
    check("fits in an answer", len(everything.model_dump_json()) < 100 * 1024)
    # EIA's series of regular gasoline and diesel.
    fuel = await get_transport(["gasoline_price", "diesel_price"], "2026-09", "2026-09")
    check("fuel", [s.observations[0].value for s in fuel.series], [4.355, 6.291])


async def check_answers() -> None:
    figures = [
        CitedFigure(source="bts", series_id="traffic_deaths", period=p, value=v)
        for p, v in (("2023", "41,025"), ("2023-Q2", "9,055"))
    ]
    result = await check_answer("How many died on the roads in 2023?", figures)
    check("confirmed", result.confirmed, [0])
    check("caught", [p.check for p in result.problems], ["value"])


async def check_scripts() -> None:
    for language in SAVE:
        for arguments in (
            {"series": ["traffic_deaths", "transit_trips"], "yearly": True},
            {"series": list(SERIES), "start": "2023", "end": "2025"},
            {
                "series": ["air_passengers", "vehicle_miles", "freight_index"],
                "seasonally_adjusted": True,
            },
        ):
            tool = await get_transport(**arguments)
            ours = [
                (s.series, o.period, o.value)
                for s in tool.series
                for o in s.observations
            ]
            theirs = script_rows(arguments, language)
            check(f"{language} {len(ours)} rows agree", theirs == ours)


async def main() -> None:
    await check_data()
    await check_tool()
    await check_answers()
    await check_scripts()
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
