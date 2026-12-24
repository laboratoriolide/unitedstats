"""Call FEMA for real: the tools, then the scripts reproduce_code writes.

It compares the tools with two other OpenFEMA datasets, checks that the totals add up,
and compares what the Python and R scripts return with the tools. It exits with an
error if anything differs. It makes few requests, one at a time.
"""

import asyncio
import csv
import math
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from unitedstats.core.http import get_json
from unitedstats.fema import client, tools
from unitedstats.fema.constants import DECLARATION_TYPES
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    ("fema_get_disaster_totals", {}),
    ("fema_get_disaster_totals", {"group_by": ["state"], "start_year": 2003}),
    (
        "fema_search_disasters",
        {"query": "helene", "order_by": "largest", "limit": 200},
    ),
]
OTHER = "https://www.fema.gov/api/open/"
SHORT = {"DR": "Major Disaster", "EM": "Emergency", "FM": "Fire Management"}
problems: list[str] = []


def check(what: str, found: float, wanted: float, tolerance: float = 0) -> None:
    print(f"{what}: {found:,.2f} against {wanted:,.2f}")
    if abs(found - wanted) > tolerance:
        problems.append(f"{what} is {found:,.2f}, not {wanted:,.2f}")


async def other(entity: str, **params: str) -> list[dict]:
    query = {f"${k}": v for k, v in params.items()} | {
        "$top": "10000",
        "$count": "true",
    }
    reply = await get_json(OTHER + entity, query)
    rows = reply[entity.split("/")[1]]
    if len(rows) != reply["metadata"]["count"]:
        problems.append(f"{entity} was cut at {len(rows)} rows")
    return rows


async def compare_datasets() -> None:
    # The list of declared areas, from which the disasters of 2024 are counted again.
    areas = await other(
        "v2/DisasterDeclarationsSummaries",
        select="disasterNumber,declarationType,state",
        filter="declarationDate ge '2024-01-01T00:00:00.000Z' and "
        "declarationDate lt '2025-01-01T00:00:00.000Z'",
    )
    kinds = Counter(
        DECLARATION_TYPES[SHORT[kind]]
        for _, kind in {(a["disasterNumber"], a["declarationType"]) for a in areas}
    )
    row = (await tools.fema_get_disaster_totals(start_year=2024, end_year=2024)).rows[0]
    check("Major disasters, 2024", row.major_disasters, kinds["major_disaster"])
    check("Emergencies, 2024", row.emergencies, kinds["emergency"])
    check("Fires, 2024", row.fires, kinds["fire"])

    # The projects behind the Public Assistance of Hurricane Irma in Florida. The two
    # datasets are refreshed on different days, so they need not match to the dollar.
    projects = await other(
        "v1/PublicAssistanceFundedProjectsSummaries",
        filter="disasterNumber eq 4337",
    )
    irma = (await tools.fema_search_disasters(query="4337")).disasters[0]
    paid = irma.public_assistance or 0
    check(
        "Public Assistance for Irma in Florida",
        paid,
        sum(float(p["federalObligatedAmount"] or 0) for p in projects),
        0.05 * paid,
    )


async def adds_up() -> None:
    data = await client.load()
    whole = (await tools.fema_get_disaster_totals(group_by=[])).rows[0]
    check("Declarations", whole.declarations, len(data.disasters))
    for group in ("year", "state", "incident_type"):
        rows = (await tools.fema_get_disaster_totals(group_by=[group])).rows
        check(
            f"Aid by {group}",
            sum(r.total_assistance or 0 for r in rows),
            whole.total_assistance or 0,
            1,
        )
        check(
            f"Disasters by {group}",
            sum(r.declarations for r in rows),
            whole.declarations,
        )
    first = min(d.declared for d in data.disasters if d.public_assistance)
    print("First declaration with Public Assistance:", first)
    first = min(d.declared for d in data.disasters if d.individual_assistance)
    print("First declaration with Individual Assistance:", first)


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
    if value is None or isinstance(value, str):
        return text == (value or "NA")
    # R writes 15 digits.
    return math.isclose(float(text), value, rel_tol=1e-14, abs_tol=0.02)


async def main() -> None:
    await compare_datasets()
    await adds_up()
    for tool, arguments in CASES:
        result = await getattr(tools, tool)(**arguments)
        wanted = [
            r.model_dump() for r in getattr(result, "rows", None) or result.disasters
        ]
        print(*wanted[:12], result.citation, *result.warnings, sep="\n")
        for language in RUNNER:
            await asyncio.sleep(2)
            rows = script_rows(tool, arguments, language)
            print(f"{tool} {arguments} {language}: {len(rows)} rows")
            if len(rows) != len(wanted) or not all(
                same(text, tool_row[name])
                for row, tool_row in zip(rows, wanted, strict=True)
                for name, text in row.items()
            ):
                problems.append(f"the {language} script of {tool} {arguments} differs")
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
