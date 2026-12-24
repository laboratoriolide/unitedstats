"""Call Treasury for real: the tools, then the scripts reproduce_code writes.

It compares the tools with figures Treasury printed elsewhere, checks that each
dataset adds up, and compares what the Python and R scripts return with the tools. It
exits with an error if anything differs.
"""

import asyncio
import csv
import math
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from unitedstats.reproduce.tools import reproduce_code
from unitedstats.treasury import client, constants, tools

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    (
        "treasury_get_debt",
        {"frequency": "day", "start": "1997-09-01", "end": "2001-08-01"},
    ),
    ("treasury_get_debt", {"frequency": "month_end", "start": "2001-01"}),
    ("treasury_get_debt", {"frequency": "fiscal_year", "start": "1789"}),
    ("treasury_get_budget", {}),
    ("treasury_get_budget", {"frequency": "month", "start": "2013-10"}),
    ("treasury_get_budget_breakdown", {"months": ["2015-03", "2025-09", "2026-09"]}),
    ("treasury_get_interest_rates", {"start": "2001-01", "security": "bills"}),
    ("treasury_get_interest_expense", {"start": "2010"}),
    ("treasury_get_interest_expense", {"frequency": "month", "start": "2010-05"}),
]
problems: list[str] = []


def expect(what: str, found: float, wanted: float, tolerance: float) -> None:
    print(f"{what}: {found:,.2f}")
    if abs(found - wanted) > tolerance:
        problems.append(f"{what} is {found:,.2f}, not {wanted:,.2f}")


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
        return text == value.removeprefix("FY")
    # R writes 15 digits.
    return math.isclose(float(text), value, rel_tol=1e-14, abs_tol=0.02)


async def published() -> None:
    # Monthly Treasury Statement of November 2026 (PDF), Table 2, in millions.
    # fiscaldata.treasury.gov/static-data/published-reports/mts/
    row = (
        await tools.treasury_get_budget("month", "2026-11", "2026-11", "2026-11")
    ).rows[0]
    expect("Receipts, November 2026", row.receipts / 1e6, 357_099, 1)
    expect("Outlays, November 2026", row.outlays / 1e6, 539_677, 1)
    expect("Deficit, November 2026", row.deficit / 1e6, 182_578, 1)
    row = (
        await tools.treasury_get_budget("fiscal_year", "2027", "2027", "2026-11")
    ).rows[0]
    expect("Deficit, October and November 2026", row.deficit / 1e6, 586_641, 1)

    daily = await tools.treasury_get_debt("day", "2025-09-30", "2025-09-30")
    yearly = await tools.treasury_get_debt("fiscal_year", "2025", "2025")
    expect(
        "Debt at the end of fiscal 2025",
        daily.rows[0].total,
        yearly.rows[0].total,
        0.01,
    )
    parts = (daily.rows[0].held_by_public or 0) + (daily.rows[0].intragovernmental or 0)
    expect("Its two parts", parts, daily.rows[0].total, 0.02)


async def adds_up() -> None:
    """Every line of Table 1 is read as the fiscal year its heading names."""
    raw = (await client.fetch(client.Request(constants.BUDGET))).rows
    headings = 0
    for row in raw:
        name = str(row["classification_desc"])
        if name.startswith("FY"):
            headings += 1
            printed = str(row["record_date"])[:7]
            year = client.fiscal_year(printed) - (row["sequence_number_cd"] == "1")
            if name.split() != ["FY", str(year)]:
                problems.append(f"the {printed} statement calls {year} {name!r}")
    print(f"{headings} headings read")

    years = (await tools.treasury_get_budget("fiscal_year", "2014")).rows
    months = (await tools.treasury_get_budget("month", "2013-10")).rows
    for year in years:
        label = year.period.removeprefix("FY")
        inside = [m for m in months if str(client.fiscal_year(m.period)) == label]
        if len(inside) != year.months:
            problems.append(
                f"{year.period} has {len(inside)} months, not {year.months}"
            )
        expect(
            f"Deficit {year.period}", sum(m.deficit for m in inside), year.deficit, 1
        )
        expect("  outlays less receipts", year.outlays - year.receipts, year.deficit, 1)

    newest = await tools.treasury_get_budget_breakdown()
    for side, total in (("receipts", years[0].receipts), ("outlays", years[0].outlays)):
        lines = [r for r in newest.rows if r.side == side]
        parts = sum(r.fiscal_year_to_date or 0 for r in lines if r.category != "Total")
        expect(f"{side} by line, {newest.rows[0].month}", parts, total, 1)

    interest = (await tools.treasury_get_interest_expense("fiscal_year", "2011")).rows
    monthly = (await tools.treasury_get_interest_expense("month", "2010-10")).rows
    for year in interest:
        label = year.period.removeprefix("FY")
        inside = [
            m.total for m in monthly if str(client.fiscal_year(m.period)) == label
        ]
        if len(inside) != year.months:
            problems.append(
                f"interest {year.period}: {len(inside)} months, not {year.months}"
            )
        expect(f"Interest {year.period}", sum(inside), year.total, 1)


async def main() -> None:
    await published()
    await adds_up()
    for tool in ("treasury_get_debt", "treasury_get_interest_rates"):
        result = await getattr(tools, tool)()
        print(result.rows[0], result.citation, sep="\n")

    jobs = [(t, a, language) for t, a in CASES for language in RUNNER]
    with ThreadPoolExecutor(4) as pool:
        outputs = list(pool.map(lambda job: script_rows(*job), jobs))
    for (tool, arguments, language), rows in zip(jobs, outputs, strict=True):
        wanted = [
            r.model_dump() for r in (await getattr(tools, tool)(**arguments)).rows
        ]
        different = len(rows) != len(wanted) or not all(
            same(text, tool_row[name])
            for row, tool_row in zip(rows, wanted, strict=True)
            for name, text in row.items()
        )
        print(f"{tool} {arguments} {language}: {len(rows)} rows")
        if different:
            problems.append(f"the {language} script of {tool} {arguments} differs")
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
