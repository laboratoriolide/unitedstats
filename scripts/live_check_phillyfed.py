"""Read the Philadelphia Fed's real files: the tools, then the scripts they can write.

It compares past figures with the ones BLS and BEA printed in their news releases and with the
Philadelphia Fed's own files of first, second and third releases, and what the Python
and R scripts return with the tool. It exits with an error if anything differs.
"""

import asyncio
import csv
import io
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from openpyxl import load_workbook

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.core.http import get_file
from unitedstats.phillyfed import client, constants, files, gdp
from unitedstats.phillyfed.tools import (
    phillyfed_get_gdp_revisions,
    phillyfed_get_payroll_revisions,
)
from unitedstats.reproduce.tools import reproduce_code

OWN_FILE = constants.FILE.replace("employMvMd", "employ_level_first_second_third")
OWN_GDP = constants.GDP_FILE.replace("routputMvQd", "routput_first_second_third")
JOBS = "phillyfed_get_payroll_revisions"
GDP = "phillyfed_get_gdp_revisions"
SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    (JOBS, {}),
    (JOBS, {"months": ["1939-01", "1965-01", "2003-06", "2025-09", "2026-09"]}),
    (JOBS, {"months": ["2008-09", "2025-10"], "every_version": True}),
    (JOBS, {"as_of": "2026-11"}),
    # The government was shut down, so the report of September still stood.
    (JOBS, {"as_of": "2025-10", "months": ["2025-08"]}),
    (GDP, {}),
    (GDP, {"quarters": ["1947-Q1", "1965-Q3", "1995-Q4", "2008-Q4", "2025-Q3"]}),
    (GDP, {"quarters": ["2008-Q3", "2020-Q2"], "every_version": True}),
    (GDP, {"as_of": "2026-11"}),
]
problems: list[str] = []


def expect(what: str, found: object, wanted: object) -> None:
    print(f"{what}: {found}")
    if found != wanted:
        problems.append(f"{what} is {found}, not {wanted}")


async def known_figures() -> None:
    # Benchmark question 2: the report of November 6, 2026 said 60,000.
    result = await phillyfed_get_payroll_revisions(["2026-09"], as_of="2026-11")
    expect("September 2026, November", result.months[0].versions[0].change, 60)
    print(result.citation, result.warnings, result.provenance, sep="\n")
    # Benchmark question 5: BEA's advance estimate of October 29, 2026.
    growth = await phillyfed_get_gdp_revisions(["2026-Q3"])
    first = growth.quarters[0].versions[0]
    expect("Third quarter of 2026", (first.estimate, first.growth), ("first", 3.4))
    print(growth.model_dump_json(indent=1))


async def own_releases() -> None:
    """Every first, second and third release the Philadelphia Fed lists itself."""
    vintages, _, _ = await client.load()
    file = await get_file(OWN_FILE)
    sheet = load_workbook(
        files.without_properties(file.content), read_only=True, data_only=True
    )["DATA"]
    compared, off = 0, []
    for row in sheet.iter_rows(min_row=6, values_only=True):
        if not row[0]:
            continue
        month = str(row[0]).replace(":", "-")
        # A shutdown moved the reports of late 2025, and that file leaves gaps there.
        if "2025-07" <= month <= "2025-10":
            continue
        found = client.versions(vintages, month)
        for number, own in enumerate(row[1:4]):
            if not isinstance(own, int | float):
                continue
            compared += 1
            ours = found[number].change if number < len(found) else None
            if ours != own:
                off.append((month, number + 1, own, ours))
    print(f"{compared} releases compared, {len(off)} differ: {off[:20]}")
    if compared < 2_000 or off:
        problems.append(f"{len(off)} of {compared} releases differ")


async def own_estimates() -> None:
    """The same for GDP, where BEA published on time."""
    table, _, _ = await gdp.load()
    file = await get_file(OWN_GDP)
    sheet = load_workbook(
        files.without_properties(file.content), read_only=True, data_only=True
    )["DATA"]
    compared, off = 0, []
    for row in sheet.iter_rows(min_row=6, values_only=True):
        if not row[0]:
            continue
        quarter = str(row[0]).replace(":", "-")
        found = {v.estimate: v.growth for v in gdp.versions(table, quarter)}
        for name, own in zip(gdp.ESTIMATES, row[1:4], strict=True):
            if not isinstance(own, int | float) or found.get(name) is None:
                continue
            compared += 1
            if abs(found[name] - own) > 0.0501:
                off.append((quarter, name, own, found[name]))
    print(f"{compared} GDP estimates compared, {len(off)} differ: {off[:20]}")
    if compared < 600 or off:
        problems.append(f"{len(off)} of {compared} GDP estimates differ")


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    code = reproduce_code(tool, arguments, language).scripts[0].code
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(code + SAVE[language])
        done = subprocess.run(
            [RUNNER[language], str(path)],
            cwd=folder,
            check=False,
            capture_output=True,
            text=True,
        )
        if done.returncode:
            problems.append(f"the {language} script failed: {done.stderr[-800:]}")
            return []
        return list(csv.DictReader(io.StringIO((Path(folder) / "out.csv").read_text())))


def same(text: str, value: str | float | None) -> bool:
    if value is None:
        return text == "NA"
    if isinstance(value, str):
        return text == value
    return abs(float(text) - value) < 1e-6


async def scripts() -> None:
    for tool, arguments in CASES:
        if tool == JOBS:
            jobs = await phillyfed_get_payroll_revisions(**arguments)
            wanted = [
                {"month": m.month, **v.model_dump()}
                for m in jobs.months
                for v in m.versions
            ]
        else:
            result = await phillyfed_get_gdp_revisions(**arguments)
            wanted = [
                {"quarter": q.quarter, **v.model_dump(exclude={"estimate"})}
                for q in result.quarters
                for v in q.versions
            ]
        for language in RUNNER:
            rows = script_rows(tool, arguments, language)
            print(f"{tool} {arguments} {language}: {len(rows)} rows")
            if len(rows) != len(wanted) or not all(
                same(row[name], value)
                for row, expected in zip(rows, wanted, strict=True)
                for name, value in expected.items()
            ):
                problems.append(f"the {language} script of {tool} {arguments} differs")


async def answer() -> None:
    cited = CitedFigure(
        value="60,000",
        period="2026-09",
        series_id="payrolls/2026-11",
        source="phillyfed",
        unit="jobs",
        measure="change",
    )
    wrong = cited.model_copy(update={"value": "29,000"})
    result = await check_answer(
        "How many jobs did the US add in September 2026 before it was revised?",
        [cited, wrong],
    )
    expect("Confirmed by check_answer", result.confirmed, [0])


async def layout() -> None:  # TEMPORARY: prints a piece for the tests
    file = await get_file(constants.GDP_FILE)
    book = load_workbook(files.without_properties(file.content), read_only=True)
    rows = list(book.worksheets[0].iter_rows(values_only=True))
    print("SHEETS", book.sheetnames, len(rows), len(rows[0]), rows[0][:3], rows[1][:3])
    print("PIECE", *rows[0][-35:])
    for row in rows[-20:]:
        print("PIECE", row[0], *row[-35:])
    own = await get_file(OWN_GDP)
    book = load_workbook(files.without_properties(own.content), read_only=True)
    for sheet in book:
        print(
            "OWN", sheet.title, *list(sheet.iter_rows(values_only=True))[:9], sep="\n"
        )


async def main() -> None:
    await layout()
    start = time.monotonic()
    vintages, _, _ = await client.load()
    print(f"Read in {time.monotonic() - start:.1f} s")
    print(len(vintages.months), "months,", len(vintages.releases), "reports")
    print("No report in", [m for m, r in vintages.standing.items() if m != r])
    await known_figures()
    await own_releases()
    await own_estimates()
    await scripts()
    await answer()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
