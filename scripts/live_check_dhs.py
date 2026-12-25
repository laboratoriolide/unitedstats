"""Read DHS's and CBP's real pages: the tools, then the scripts reproduce_code writes.

It compares the tools with figures printed elsewhere, shows what the tables print in
place of a number, tries everyday country names, and compares what the Python and R
scripts return with the tools. It exits with an error if anything differs.
"""

import asyncio
import csv
import re
import subprocess
import sys
import tempfile
from html import unescape
from pathlib import Path

from unitedstats.census.questions import PARTNERS
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.http import get_page
from unitedstats.dhs import constants, countries, encounters, tools, yearbook
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# Complete years, summed from CBP's files by livinginguatemala.com/diaspora/
# guatemalan-border-encounters-cbp, read 2026-12-24.
GUATEMALA = {"FY2022": 233_061, "FY2023": 221_849, "FY2024": 206_971}
GUATEMALA |= {"FY2025": 40_617, "FY2026": 18_319}
# The titles of the pages, up to the fiscal years, read 2026-12-25.
TITLES = {
    "permanent_residents": "Persons Obtaining Lawful Permanent Resident Status by "
    "Region and Country of Birth",
    "naturalizations": "Persons Naturalized by Region and Country of Birth",
    "classes": "Persons Obtaining Lawful Permanent Resident Status by Broad Class of "
    "Admission and Region and Country of Birth",
}
problems: list[str] = []


def expect(what: str, found: object, wanted: object) -> None:
    print(f"{what}: {found} (expected {wanted})")
    if found != wanted:
        problems.append(f"{what} is {found}, not {wanted}")


async def tables() -> None:
    pages = {**constants.TABLES, "classes": constants.CLASS_TABLE}
    for measure_, table in pages.items():
        page = (await get_page(table.url)).content.decode()
        grid = yearbook.parse(page.encode())
        cells = re.findall(r"<td[^>]*>([^<]*)</td>", page)
        odd = {c for c in cells if not re.search(r"[A-Za-z]{2}|^[\d,]+$", c.strip())}
        print(f"\nTable {table.number}: {len(grid.countries)} countries, odd: {odd}")
        title = re.search(r"<title>(.*?)</title>", page, re.DOTALL)
        found = " ".join(unescape(title[1]).split()) if title else ""
        wanted = f"Table {table.number}. {TITLES[measure_]}"
        expect(f"title of {measure_}", found.split(":")[0], wanted)
        text = re.sub(r"<script.*?</script>|<[^>]+>", " ", page.split("</table>")[-1])
        print(" ".join(unescape(text).split())[:1500])
        for name in PARTNERS:
            try:
                countries.find(name, grid.rows)
            except (InvalidInput, NotFound) as exc:
                print("  ", exc)
    green = await tools.dhs_get_immigration("permanent_residents", ["Ecuador"])
    classes = await tools.dhs_get_green_card_classes(["Ecuador"])
    # The two tables have to agree.
    expect(
        "Ecuador, green cards, 2024",
        green.countries[0].values[0].persons,
        classes.countries[0].persons["Total"],
    )
    for measure in constants.TABLES:
        top = await tools.dhs_get_immigration(measure, start_year=2024)
        print(measure, [(c.country, c.values[0].persons) for c in top.countries])


async def border() -> None:
    result = await tools.dhs_get_border_encounters(
        ["Guatemala", "Ecuador", "Total"], start_fiscal_year=2021
    )
    print("\n".join(result.files), result.latest_month, result.citation, sep="\n")
    found = {o.period: o.encounters for o in result.citizenships[0].observations}
    for period, wanted in GUATEMALA.items():
        expect(f"Guatemala, {period}", found[period], wanted)
    for one in result.citizenships[1:]:
        for o in one.observations:
            print(one.citizenship, o.model_dump(exclude_none=True))
    everything, *_ = await encounters.load(2021)
    print(sorted({k.citizenship for k in everything}))


def script_rows(tool: str, arguments: dict, language: str) -> dict:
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
            return {(r[0], r[1]): r[2:] for r in list(csv.reader(file))[1:]}


async def scripts() -> None:
    cases: list[tuple[str, dict, dict]] = []
    for measure in constants.TABLES:
        years = await tools.dhs_get_immigration(measure)
        wanted = {
            (c.country, str(v.fiscal_year)): [str(v.persons)]
            for c in years.countries
            for v in c.values
        }
        cases.append(("dhs_get_immigration", {"measure": measure}, wanted))
    classes = await tools.dhs_get_green_card_classes()
    wanted = {
        (c.country, k): [str(v)]
        for c in classes.countries
        for k, v in c.persons.items()
    }
    cases.append(("dhs_get_green_card_classes", {}, wanted))
    for arguments in (
        {"start_fiscal_year": 2021},
        {"border": "northern", "frequency": "month"},
    ):
        result = await tools.dhs_get_border_encounters(
            ["Ecuador", "India"], **arguments
        )
        wanted = {
            (c.citizenship, o.period): [
                str(n)
                for n in (o.encounters, o.apprehensions, o.inadmissibles, o.expulsions)
            ]
            for c in result.citizenships
            for o in c.observations
            if o.encounters
        }
        cases.append(("dhs_get_border_encounters", arguments, wanted))
    for tool, arguments, wanted in cases:
        both = [script_rows(tool, arguments, language) for language in RUNNER]
        print(f"{tool} {arguments}: {len(both[0])} rows")
        if both[0] != both[1]:
            problems.append(f"the two scripts of {tool} {arguments} differ")
        if not wanted or any(both[0].get(key) != row for key, row in wanted.items()):
            problems.append(f"the scripts of {tool} {arguments} differ from the tool")


async def main() -> None:
    await tables()
    await border()
    await scripts()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
