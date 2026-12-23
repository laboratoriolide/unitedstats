"""Read the real Census files: the tools, then the scripts reproduce_code writes.

The unit tests use small copies of the files. This checks the published ones against
figures read on census.gov, and that the Python and R scripts agree with the tools.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from unitedstats.calc.tools import calc_difference_test
from unitedstats.census import acs, questions, report, trade
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
problems = []


def check(what: str, found: object, expected: object) -> None:
    good = found == expected
    print("ok  " if good else "FAIL", what, found)
    if not good:
        problems.append(f"{what}: found {found}, expected {expected}")


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    code = reproduce_code(tool, arguments, language).scripts[0].code
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


def number(text: str) -> float | None:
    return None if text == "NA" else float(text)


async def check_trade() -> None:
    arguments = {"partners": ["Ecuador"], "start_year": 2025, "end_year": 2025}
    result = await trade.get_trade(["Ecuador"], 2025, 2025, "annual")
    year = result.partners[0].observations[0]
    found = [round(v, 1) for v in (year.exports, year.imports, year.balance)]
    # Census can revise 2025 in its yearly revision each June.
    check("trade with Ecuador, 2025", found, [8505.6, 9048.9, -543.3])
    for language in RUNNER:
        row = script_rows("census_get_trade", arguments, language)[0]
        same = [round(float(row[c]), 1) for c in ("exports", "imports", "balance")]
        check(f"trade, {language} script", same, found)
    everyone = await trade.get_trade(["all countries"], 2025, 2025, "annual")
    names = {p.name for p in everyone.partners}
    data = (await trade.files.load(trade.constants.TRADE_FILE, trade.parse)).value
    lost = []
    for partner in questions.PARTNERS:
        try:
            trade._code(partner, data, [])
        except ValueError as exc:
            lost.append(str(exc))
    check("plan_query's partners missing from the file", lost, [])
    print("     partners in 2025:", len(names))


async def check_acs() -> None:
    nation = ["United States"]
    income = await acs.get_acs(["B19013_001"], nation, [2025], "1-year")
    figure = income.observations[0]
    check(
        "ACS median income, 2025",
        (figure.estimate, figure.margin_of_error),
        (84780, 215),
    )
    origin = await acs.get_acs(["B03001_021"], nation, [2024, 2025], "1-year")
    new, old = origin.observations
    check(
        "Ecuadorian origin, 2024 and 2025",
        (old.estimate, old.margin_of_error, new.estimate, new.margin_of_error),
        (1044023, 36540, 1068919, 39874),
    )
    test = calc_difference_test(
        old.estimate, old.margin_of_error, new.estimate, new.margin_of_error
    )
    check("significant change", test.significant, False)

    table = await acs.get_acs(["B03001"], nation, [2025], "1-year")
    labels = {line.variable: line.label for line in table.variables}
    wrong = {
        name: labels.get(variable)
        for name, variable in questions.ORIGINS.items()
        if not (labels.get(variable) or "").lower().endswith("> " + name)
    }
    check("plan_query's origins with another label", wrong, {})
    check("Hispanic line", labels[questions.HISPANIC], "Total > Hispanic or Latino")
    for query, variable in [
        ("median household income", "B19013_001"),
        ("Ecuadorian", "B03001_021"),
        ("total population", "B01003_001"),
    ]:
        matches = (await acs.search(query, "1-year", None)).matches
        check(f"search {query!r}", matches[0].variable, variable)

    for dataset, year in [("1-year", 2025), ("5-year", 2024)]:
        arguments = {
            "variables": ["B19013_001"],
            "geographies": ["United States", "all states", "all counties in Texas"],
            "years": [year],
            "dataset": dataset,
        }
        result = await acs.get_acs(*arguments.values())
        expected = {
            o.geo_id: (o.estimate, o.margin_of_error) for o in result.observations
        }
        states = sum(g.startswith("040") for g in expected)
        counties = sum(g.startswith("050") for g in expected)
        missing = [o.geography for o in result.observations if o.estimate is None]
        print(f"     {dataset} {year}: {states} states, {counties} counties")
        print("     without a value:", missing)
        check(f"{dataset}: states", states, 52)
        if dataset == "5-year":
            check(f"{dataset}: Texas counties", counties, 254)
        for language in RUNNER:
            rows = script_rows("census_get_acs", arguments, language)
            found = {
                r["geo_id"]: (number(r["estimate"]), number(r["margin_of_error"]))
                for r in rows
            }
            differ = {k for k in expected if found.get(k) != expected[k]}
            check(f"{dataset}, {language} script: places that differ", differ, set())


async def check_report() -> None:
    result = await report.get_report_table(1, "All households")
    row = result.rows[0]
    figures = dict(zip(result.columns, row.values, strict=True))
    check(
        "income report median, 2025",
        figures["2025 | Median income (dollars) | Estimate"],
        87460,
    )
    check("marked as significant", len(row.significant), 1)
    for table in range(1, 13):
        parsed = await report.get_report_table(table, None)
        print(f"     table {table}: {parsed.total_rows} rows; {parsed.title}")
        print("       columns:", parsed.columns[:3], "...", len(parsed.columns))
        empty = [r.label for r in parsed.rows if not any(r.values)]
        print("       rows without a figure:", empty)
        check(f"table {table} has notes", bool(parsed.notes), True)
    history = await report.get_report_table(2, "ALL RACES")
    print("     table 2, ALL RACES:", history.rows[0].label, history.rows[-1].label)


async def main() -> None:
    await check_trade()
    await check_acs()
    await check_report()
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
