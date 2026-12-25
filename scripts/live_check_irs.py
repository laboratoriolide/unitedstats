"""Read the IRS's real files: the tools, then the scripts reproduce_code writes.

It compares the tools with figures the IRS prints elsewhere (the Migration Data Users
Guide and the Excel table for the nation), checks that the files agree with each
other in every year, and compares what the Python and R scripts return with the tools.
It exits with an error if anything differs.
"""

import asyncio
import csv
import io
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

from unitedstats.core.http import get_file
from unitedstats.irs import constants, files, migration, tools
from unitedstats.irs.constants import CLASSES, ITEMS, STATES
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
# irs.gov/pub/irs-soi/2324inpublicmigdoc.pdf, sections E.1.a and E.2.a, read
# 2026-12-24: returns, people and AGI. The guide's title says 2023-2024, but its
# examples are the figures of 2021-2022.
GUIDE = {
    ("HI", "left"): (28636, 55721, 2203694),
    ("HI", "left_abroad"): (882, 2110, 75232),
    ("HI", "moved_within_state"): (2836, 4638, 185700),
    ("HI", "stayed"): (564311, 1074790, 48757911),
    ("VA", "arrived"): (133320, 233305, 11563979),
    ("VA", "arrived_from_abroad"): (4229, 10676, 454554),
    ("VA", "moved_within_state"): (195148, 340886, 14509627),
    ("VA", "stayed"): (3121183, 6304124, 344964932),
}
# What the Excel table prints over the amount of each item, read 2026-12-25. Notes
# such as [13] follow some of them.
LABELS = {
    "agi": "Adjusted gross income (AGI)",
    "total_income": "Total income",
    "wages": "Salaries and wages in AGI",
    "interest": "Taxable interest",
    "dividends": "Ordinary dividends",
    "business_income": "Business or profession net income (less loss)",
    "capital_gains": "Net capital gain (less loss)",
    "ira_distributions": "Taxable individual retirement arrangements distributions",
    "pensions": "Taxable pensions and annuities",
    "social_security": "Taxable social security benefits",
    "unemployment": "Unemployment compensation",
    "partnership_income": "Partnership/S-corp net income (less loss)",
    "itemized_deductions": "Total itemized deductions",
    "state_local_income_tax": "State and local income taxes",
    "real_estate_tax": "Real estate taxes",
    "mortgage_interest": "Home mortgage interest paid",
    "charitable_contributions": "Total charitable contributions",
    "taxable_income": "Taxable income",
    "income_tax": "Income tax after credits",
    "total_tax": "Total tax liability",
    "earned_income_credit": "Earned income credit",
    "additional_child_tax_credit": "Additional child tax credit",
    "refunds": "Overpayments refunded",
}
CASES = [
    (
        "irs_get_state_income",
        {"states": ["US", "Texas", "PR"], "years": [2014, 2018, 2023]},
    ),
    (
        "irs_get_state_income",
        {
            "states": ["CA"],
            "years": [2023],
            "items": ["agi", "earned_income_credit"],
            "by_income_class": True,
        },
    ),
    (
        "irs_get_state_income",
        {
            "states": ["all states"],
            "years": [2023],
            "items": ["income_tax"],
            "rank_by": "percent_of_agi",
        },
    ),
    ("irs_get_state_migration", {"years": [2012, 2024]}),
    ("irs_get_state_migration", {"years": [2024], "rank_by": "net_agi"}),
    ("irs_get_migration_flows", {"state": "TX", "years": [2024]}),
    (
        "irs_get_migration_flows",
        {"state": "WY", "years": [2022], "rank_by": "people_in", "top": 60},
    ),
]
problems: list[str] = []


def expect(what: str, fine: bool) -> None:
    if not fine:
        problems.append(what)


async def income_files() -> None:
    for year in range(constants.INCOME_FIRST_YEAR, constants.INCOME_KNOWN_YEAR + 1):
        file = await files.load(constants.income_url(year), files.parse_income)
        nation = file.value["US", 0]
        missing = [name for name, item in ITEMS.items() if item.amount not in nation]
        zeros = [
            (state, stub, name)
            for (state, stub), row in file.value.items()
            for name, item in ITEMS.items()
            if state in STATES and item.amount in row and row[item.returns] == 0
        ]
        parts = sum(file.value["US", stub]["A00100"] for stub in CLASSES if stub)
        states = sum(
            row["A00100"]
            for (state, stub), row in file.value.items()
            if stub == 0 and state != "US"
        )
        print(
            f"{year}: AGI {nation['A00100']}, classes add {parts}, states add "
            f"{states}, missing {missing}, {len(zeros)} zero cells {zeros[:3]}"
        )
        for total in (parts, states):
            expect(f"{year}: AGI parts do not add", abs(total - nation["A00100"]) < 200)
        expect(f"{year}: columns {missing}", not missing or year == 2018)


async def income_labels() -> None:
    """Each item's column against the label in the IRS's Excel table."""
    book = openpyxl.load_workbook(
        io.BytesIO((await get_file(f"{constants.FILES}/23in54us.xlsx")).content),
        read_only=True,
        data_only=True,
    )
    labels: dict[int, list[str]] = {}
    section = ""
    for row in book.worksheets[0].iter_rows(values_only=True):
        label = " ".join(str(row[0] or "").split())
        value = row[1] if len(row) > 1 else None
        if label and "Amount" not in label:
            section = label
        if isinstance(value, int | float):
            labels.setdefault(round(value), []).append(f"{section} / {label}")
    result = await tools.irs_get_state_income(years=[2023], items=list(ITEMS))
    for row in result.rows:
        found = labels.get(row.amount, [])
        print(f"{row.item} {row.amount}: {found} | ours: {result.items[row.item]}")
        label = LABELS[row.item]
        expect(
            f"{row.item} is not the amount under {label!r} in the Excel table",
            any(text.startswith(label) for text in found),
        )


async def migration_files() -> None:
    for year in range(
        constants.MIGRATION_FIRST_YEAR, constants.MIGRATION_KNOWN_YEAR + 1
    ):
        into, out = [
            (
                await files.load(
                    constants.migration_url(year, inflow), files.parse_migration
                )
            ).value
            for inflow in (True, False)
        ]
        # The two files round AGI apart, and now and then only one withholds a flow.
        apart = [
            (a, b, x, y)
            for a in STATES
            for b in STATES
            if a != b and (x := into[a].get(b)) and (y := out[b].get(a))
            if (x.returns, x.people) != (y.returns, y.people) or abs(x.agi - y.agi) > 1
        ]
        withheld = sum(not into[a].get(b) for a in STATES for b in STATES)
        off = []
        for flows in (into, out):
            for a in STATES:
                total = flows[a][files.OTHER_STATES]
                parts = sum(
                    f.people for b in STATES if b != a and (f := flows[a].get(b))
                )
                if total and abs(total.people - parts) > 200:
                    off.append((a, total.people, parts))
        arrived = sum(f.people for a in STATES if (f := into[a][files.OTHER_STATES]))
        left = sum(f.people for a in STATES if (f := out[a][files.OTHER_STATES]))
        same = bool(into["TX"].get(files.SAME_STATE))
        stayed = sum(f.returns for a in STATES if (f := into[a][a]))
        within = sum(f.returns for a in STATES if (f := into[a].get(files.SAME_STATE)))
        print(
            f"{migration.period(year)}: arrived {arrived}, left {left}, {withheld} "
            f"withheld, {len(apart)} pairs differ {apart[:3]}, {len(off)} totals off "
            f"{off[:3]}, returns that stayed {stayed}, within the state {within}"
        )
        expect(f"{year}: inflow and outflow differ", not apart)
        expect(f"{year}: totals are off", not off)
        expect(f"{year}: same-state row", same == (year >= 2014))


async def guide() -> None:
    result = await tools.irs_get_state_migration(["HI", "VA"], [2022])
    rows = {row.state: row for row in result.rows}
    for (state, name), wanted in GUIDE.items():
        flow = getattr(rows[state], name)
        found = (flow.returns, flow.people, flow.agi)
        print(f"{state} {name}: {found} (guide: {wanted})")
        expect(f"{state} {name} is {found}, not {wanted}", found == wanted)


def flat(result) -> list[dict]:
    rows = []
    for row in result.rows:
        cells = {}
        for name, value in row.model_dump(exclude={"name"}).items():
            if isinstance(value, dict):
                cells |= {f"{name}_{measure}": v for measure, v in value.items()}
            elif value is not None or name in ("average", "percent_of_agi"):
                cells[name] = value
            else:
                cells |= {f"{name}_{m}": None for m in ("returns", "people", "agi")}
        rows.append(cells)
    return rows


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
    if value is None or isinstance(value, str):
        return text == (value or "NA")
    return text != "NA" and abs(float(text) - value) < 0.0051


async def scripts() -> None:
    for tool, arguments in CASES:
        wanted = flat(await getattr(tools, tool)(**arguments))
        for language in RUNNER:
            rows = script_rows(tool, arguments, language)
            print(f"{tool} {arguments} {language}: {len(rows)} rows")
            fine = len(rows) == len(wanted) and all(
                same(row[name], value)
                for row, expected in zip(rows, wanted, strict=True)
                for name, value in expected.items()
            )
            expect(f"the {language} script of {tool} {arguments} differs", fine)


async def main() -> None:
    await income_files()
    await income_labels()
    await migration_files()
    await guide()
    for lowest in (False, True):
        ranked = await tools.irs_get_state_migration(
            rank_by="net_people", top=5, lowest=lowest
        )
        print([(r.name, r.period, r.net.people, r.net.agi) for r in ranked.rows])
    taxes = await tools.irs_get_state_income(
        ["all states"], items=["agi"], rank_by="average", top=5
    )
    print([(r.name, r.year, r.average) for r in taxes.rows], taxes.citations)
    await scripts()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
