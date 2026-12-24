"""Call the FDIC for real: the tools, then the scripts reproduce_code writes.

It compares the tools with figures the FDIC published elsewhere or adds up itself,
and the Python and R scripts with the tools. It exits with an error if anything
differs.
"""

import asyncio
import csv
import math
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from unitedstats.fdic import client, constants, tools
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    ("fdic_get_bank_financials", {"certs": [628, 24735]}, "rows"),
    ("fdic_get_bank_financials", {"certs": [628], "start": "1984-Q1"}, "rows"),
    ("fdic_get_industry", {"start": "1984-Q1"}, "rows"),
    ("fdic_get_industry", {"state": "TX"}, "rows"),
    ("fdic_get_industry", {"frequency": "year", "start": "1934"}, "rows"),
    (
        "fdic_get_failures",
        {
            "start_year": 2008,
            "end_year": 2012,
            "include_assistance": True,
            "limit": 500,
        },
        "banks",
    ),
    ("fdic_get_local_deposits", {"state": "TX", "limit": 500}, "banks"),
    (
        "fdic_get_local_deposits",
        {"state": "VA", "county": "Richmond City", "limit": 500},
        "banks",
    ),
]
problems: list[str] = []


def expect(what: str, found: object, wanted: object) -> None:
    print("ok  " if found == wanted else "FAIL", what, found)
    if found != wanted:
        problems.append(f"{what} is {found}, not {wanted}")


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
        with open(Path(folder) / "out.csv") as file:
            return list(csv.DictReader(file))


def same(text: str, value: str | float | None) -> bool:
    if value is None:
        return text == "NA"
    if isinstance(value, str):
        return text == value
    # R writes 15 digits.
    return math.isclose(float(text), value, rel_tol=1e-13, abs_tol=1e-9)


async def published() -> None:
    # Quarterly Banking Profile, third quarter of 2026: "4,205 insured commercial
    # banks and savings institutions", net income of $84.8 billion.
    # content.govdelivery.com/accounts/USFDIC/bulletins/4333b7d
    quarter = (
        await tools.fdic_get_industry("quarter", None, "2026-Q3", "2026-Q3")
    ).rows
    expect("institutions, 2026-Q3", quarter[0].institutions, 4205)
    income = round((quarter[0].net_income or 0) / 1e6, 1)
    expect("net income, 2026-Q3, billions", income, 84.8)

    result = await tools.fdic_get_failures(2005, 2024, limit=0)
    counts = {y.year: y.count for y in result.years}
    # FDIC, Bank Failures in Brief.
    for year, wanted in ((2005, 0), (2008, 25), (2009, 140), (2010, 157), (2023, 5)):
        expect(f"failures in {year}", counts[year], wanted)
    history = await tools.fdic_get_failures(1934, include_assistance=True, limit=3)
    expect("years since 1934", len(history.years), history.years[0].year - 1933)
    print("     failures and assistance since 1934:", history.total)
    for bank in history.banks:
        print("    ", bank.date, bank.name, bank.state, bank.estimated_loss)

    for name, cert in (
        ("Wells Fargo", 3511),
        ("Bank of America", 3510),
        ("Chase", 628),
        ("Silicon Valley Bank", 24735),
    ):
        found = await tools.fdic_search_banks(name, include_closed=True)
        expect(f"first bank for {name!r}", found.banks[0].cert, cert)
    last = (await tools.fdic_get_bank_financials([24735])).rows[0]
    expect("last report of Silicon Valley Bank", last.quarter, "2022-Q4")
    expect("its assets, billions", round((last.assets or 0) / 1e6), 209)


async def adds_up() -> None:
    """FDIC's own sums by state against the branches the tool adds up."""
    dataset = constants.Dataset("Summary of Deposits", "sod", ("DEPSUMBR",))
    request = client.Request(dataset, "YEAR:2026", group_by="STALPBR")
    sums = {r["STALPBR"]: r for r in (await client.fetch(request)).rows}
    for state in ("CA", "TX", "VA", "WY", "PR"):
        local = await tools.fdic_get_local_deposits(state, year=2026, limit=1)
        expect(
            f"deposits and branches in {state}",
            (local.deposits, local.branches),
            (sums[state]["sum_DEPSUMBR"], sums[state]["count"]),
        )
    top = await tools.fdic_get_local_deposits("FL", "Miami-Dade County", limit=3)
    for bank in top.banks:
        print("    ", top.area, bank.name, bank.branches, bank.deposits, bank.share)

    newest = await tools.fdic_get_industry("year")
    print("    ", newest.rows[0], newest.citation, sep="\n     ")


async def main() -> None:
    await published()
    await adds_up()
    jobs = [(t, a, language) for t, a, _ in CASES for language in RUNNER]
    with ThreadPoolExecutor(4) as pool:
        outputs = iter(list(pool.map(lambda job: script_rows(*job), jobs)))
    for tool, arguments, name in CASES:
        result = await getattr(tools, tool)(**arguments)
        wanted = [r.model_dump() for r in getattr(result, name)]
        if tool == "fdic_get_bank_financials":
            wanted.sort(key=lambda r: r["cert"])
        for language in RUNNER:
            rows = next(outputs)
            wrong = [
                (row, name, tool_row[name])
                for row, tool_row in zip(rows, wanted, strict=False)
                for name, text in row.items()
                if not same(text, tool_row[name])
            ]
            print(f"{tool} {arguments} {language}: {len(rows)} rows")
            if wrong or len(rows) != len(wanted):
                print(len(wanted), wrong[:2])
                problems.append(f"the {language} script of {tool} {arguments} differs")
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
