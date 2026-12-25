"""Read the Philadelphia Fed's real file: the tool, then the scripts it can write.

It compares past figures with the ones BLS printed in its news releases and with the
Philadelphia Fed's own file of first, second and third releases, and what the Python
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
from unitedstats.phillyfed import client, constants
from unitedstats.phillyfed.tools import phillyfed_get_payroll_revisions
from unitedstats.reproduce.tools import reproduce_code

OWN_FILE = constants.FILE.replace("employMvMd", "employ_level_first_second_third")
SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    {},
    {"months": ["1939-01", "1965-01", "2003-06", "2025-09", "2026-09"]},
    {"months": ["2008-09", "2025-10"], "every_version": True},
    {"as_of": "2026-11"},
    # The government was shut down, so the report of September still stood.
    {"as_of": "2025-10", "months": ["2025-08"]},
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


async def own_releases() -> None:
    """Every first, second and third release the Philadelphia Fed lists itself."""
    vintages, _, _ = await client.load()
    file = await get_file(OWN_FILE)
    sheet = load_workbook(
        client._without_properties(file.content), read_only=True, data_only=True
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


def script_rows(arguments: dict, language: str) -> list[dict[str, str]]:
    tool = "phillyfed_get_payroll_revisions"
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


async def scripts() -> None:
    for arguments in CASES:
        result = await phillyfed_get_payroll_revisions(**arguments)
        wanted = [
            {
                k: "NA" if v is None else str(v)
                for k, v in {"month": m.month, **version.model_dump()}.items()
            }
            for m in result.months
            for version in m.versions
        ]
        for language in RUNNER:
            rows = script_rows(arguments, language)
            print(f"{arguments} {language}: {len(rows)} rows")
            if rows != wanted:
                problems.append(f"the {language} script of {arguments} differs")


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


async def main() -> None:
    start = time.monotonic()
    vintages, _, _ = await client.load()
    print(f"Read in {time.monotonic() - start:.1f} s")
    print(len(vintages.months), "months,", len(vintages.releases), "reports")
    print("No report in", [m for m, r in vintages.standing.items() if m != r])
    await known_figures()
    await own_releases()
    await scripts()
    await answer()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
