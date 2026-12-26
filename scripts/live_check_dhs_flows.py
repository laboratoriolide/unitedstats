"""Read DHS's real tables of refugees, asylum, removals and returns.

It compares the tools with figures DHS prints in its flow reports, checks that the parts
of each table add up, looks for editions newer than the ones the server reads, and
compares what the Python and R scripts of reproduce_code return with the tools. It exits
with an error if anything differs.
"""

import asyncio
import csv
import re
import subprocess
import sys
import tempfile
from html import unescape
from pathlib import Path

from unitedstats.core.errors import NotFound
from unitedstats.core.http import get_page
from unitedstats.dhs import flow_tables, flow_tools, flows
from unitedstats.dhs.constants import TOTAL
from unitedstats.dhs.flow_schemas import FlowResult
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# From DHS's flow reports, read 2026-12-25:
# topics/immigration/refugees/annual-flow-report/fy-24-refugees-flow-report,
# topics/immigration/asylees/annual-flow-report/fy24-asylees-flow-report and
# topics/immigration/immigration-enforcement/annual-flow-report/
# fy-23-immigration-enforcement-actions-flow-report. The last one rounds more.
PRINTED = [
    ("refugee_arrivals", TOTAL, "FY2024", 100_060, 0),
    ("refugee_arrivals", "Afghanistan", "FY2024", 14_680, 0),
    ("refugee_arrivals", "Venezuela", "FY2024", 11_350, 0),
    ("affirmative_asylum", TOTAL, "FY2024", 35_840, 0),
    ("affirmative_asylum", "Afghanistan", "FY2024", 25_410, 0),
    ("defensive_asylum", TOTAL, "FY2024", 32_330, 0),
    ("defensive_asylum", "Venezuela", "FY2024", 2_680, 0),
    ("removals", TOTAL, "FY2023", 180_000, 5_000),
    ("enforcement_returns", TOTAL, "FY2023", 290_000, 5_000),
    ("administrative_returns", TOTAL, "FY2023", 150_000, 5_000),
    ("removals", "Mexico", "FY2023", 89_000, 500),
    ("removals", "Honduras", "FY2023", 22_000, 500),
    ("removals", "Guatemala", "FY2023", 20_000, 500),
]
MONTHLY = [
    (TOTAL, "FY2024", 329_990),
    (TOTAL, "2024-11", 25_800),
    ("Mexico", "FY2024", 140_130),
    ("Ecuador", "FY2024", 13_110),
    ("Guatemala", "2024-10", 4_480),
]
problems: list[str] = []


def expect(what: str, ok: bool, found: object) -> None:
    print(f"{'ok' if ok else 'WRONG'}: {what}: {found}")
    if not ok:
        problems.append(f"{what}: {found}")


def flat(result: FlowResult) -> dict[tuple[str, str, str], int]:
    return {
        (n.nationality, p.period, kind): count
        for n in result.nationalities
        for p in n.periods
        for kind, count in p.counts.items()
        if count is not None
    }


async def printed() -> None:
    found: dict[tuple[str, str, str], int] = {}
    names = [TOTAL, "Afghanistan", "Venezuela"]
    for kind in flows.PROTECTION:
        found |= flat(await flow_tools.dhs_get_refugees_and_asylum(kind, names))
    result = await flow_tools.dhs_get_removals_and_returns(
        [TOTAL, "Mexico", "Honduras", "Guatemala"], start_year=2023
    )
    print(result.citation, *result.warnings, sep="\n")
    found |= flat(result)
    for kind, name, period, wanted, near in PRINTED:
        value = found.get((name, period, kind))
        good = value is not None and abs(value - wanted) <= near
        expect(f"{kind}, {name}, {period}, printed {wanted:,}", good, value)


async def layout() -> None:
    for group in (flows.REFUGEES, flows.ASYLUM, flows.REMOVALS):
        tables = [group.by_year, *group.by_nationality.values()]
        for table in tables:
            page = (await get_page(table.url)).content.decode("utf-8")
            title = re.search(r"<title>(.*?)</title>", page, re.DOTALL)
            text = " ".join(unescape(title[1]).split()) if title else ""
            wanted = f"Table {table.number}. {table.title}:"
            expect(f"title of {table.url}", text.startswith(wanted), text)
        loaded = await flow_tables.load(group)
        for kind in group.by_nationality:
            rows = loaded.counts[kind]
            for year in ("FY2023", "FY2022"):
                parts = {n: v.get(year) or 0 for n, v in rows.items() if n != TOTAL}
                total = rows[TOTAL][year] or 0
                countries = sum(v for n, v in parts.items() if n not in loaded.regions)
                # Every cell is rounded to the nearest 10.
                near = 5 * len(parts)
                good = abs(countries - total) <= near
                expect(f"sum of {kind}, {year}, total {total:,}", good, countries)


async def metrics() -> None:
    book, url = await flow_tables.load_metrics()
    print(url, book.unfinished)
    last = max(p for p in book.counts["removals"][TOTAL] if p[:2] != "FY")
    # The descriptions of the tools and the plans say so.
    expect("last month of the key metrics", last == "2024-11", last)
    rows = book.counts["removals"]
    # From DHS's monthly tables for November 2024, read 2026-12-25.
    for name, period, wanted in MONTHLY:
        good = rows[name][period] == wanted
        expect(
            f"removals, {name}, {period}, printed {wanted:,}", good, rows[name][period]
        )
    yearbook = await flow_tables.load(flows.REMOVALS)
    known = set().union(*yearbook.counts.values())
    mine = set().union(*book.counts.values())
    # Small countries, which the yearbook puts in "All other countries".
    print("only in the key metrics:", sorted(mine - known))
    lost = known - mine - yearbook.regions - set(flow_tables.NOT_COUNTRIES)
    expect("no country of the yearbook has another name there", not lost, lost)


async def editions() -> None:
    """The constants change by hand, so this says when DHS has something newer."""
    base = f"{flow_tables.TOPIC}yearbook/"
    page = (await get_page(f"{base}{flow_tables.PROTECTION_EDITION}")).content
    has_removals = "dhs repatriations: fiscal" in page.decode("utf-8").lower()
    expect("the newest yearbook has no table of removals yet", not has_removals, "")
    try:
        await get_page(f"{base}{flow_tables.PROTECTION_EDITION + 1}")
        newer = True
    except NotFound:
        newer = False
    expect("there is no newer yearbook", not newer, "")


def script_rows(tool: str, arguments: dict, language: str) -> dict:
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
            return {
                (r["nationality"], r["period"], r["kind"]): int(r["count"])
                for r in csv.DictReader(file)
            }


async def scripts() -> None:
    cases: list[tuple[str, dict]] = [
        ("dhs_get_refugees_and_asylum", {"kind": "refugees", "start_year": 1980}),
        ("dhs_get_refugees_and_asylum", {"kind": "asylum"}),
        ("dhs_get_removals_and_returns", {"start_year": 1892}),
        ("dhs_get_removals_and_returns", {"frequency": "month"}),
    ]
    for tool, arguments in cases:
        wanted = {
            key: count
            for key, count in flat(await getattr(flow_tools, tool)(**arguments)).items()
            # The scripts leave this sum to the reader.
            if key[2] != "asylum_grants" or key[0] == TOTAL
        }
        both = [script_rows(tool, arguments, language) for language in RUNNER]
        same = both[0] == both[1]
        expect(f"the two scripts of {tool} {arguments} agree", same, len(both[0]))
        good = bool(wanted) and wanted.items() <= both[0].items()
        expect(f"the scripts of {tool} {arguments} agree with it", good, len(wanted))


async def main() -> None:
    await printed()
    await layout()
    await metrics()
    await editions()
    await scripts()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
