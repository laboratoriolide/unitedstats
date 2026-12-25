"""Call USAspending for real: the tools, then the scripts reproduce_code writes.

It compares the lists in places.py with the API's, the tools with each other and with
figures of a closed year, and what the Python and R scripts return with the tools. It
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

from unitedstats.core.http import get_json, post_json
from unitedstats.reproduce.tools import reproduce_code
from unitedstats.usaspending import places, tools
from unitedstats.usaspending.client import resolve_spending
from unitedstats.usaspending.constants import API, KINDS, TIMEOUT

REFERENCES = API.replace("search/", "references/")
SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    ("usaspending_get_awards", {"country": "Ecuador", "start_year": 2008}),
    ("usaspending_get_awards", {"agency": "NASA", "frequency": "month"}),
    ("usaspending_get_awards", {"state": "Texas", "frequency": "quarter"}),
    ("usaspending_rank_awards", {"by": "agency", "country": "Ecuador"}),
    (
        "usaspending_rank_awards",
        {"by": "country", "location": "recipient", "award_type": "grants"},
    ),
    ("usaspending_rank_awards", {"by": "state", "agency": "DOD", "fiscal_year": 2024}),
]
# Words in the API's names of the award types, for the kinds that have one in common.
WORDS = {
    "grants": ("grant", "cooperative agreement"),
    "direct_payments": ("direct payment",),
    "loans": ("loan",),
}
problems: list[str] = []


def expect(what: str, found: float, wanted: float, share: float) -> None:
    print(f"{what}: {found:,.2f} against {wanted:,.2f}")
    if abs(found - wanted) > share * max(abs(wanted), 1):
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


def same(text: str, value: str | float) -> bool:
    if isinstance(value, str):
        return text == value
    # R writes 15 digits.
    return math.isclose(float(text), value, rel_tol=1e-14, abs_tol=0.02)


async def names() -> None:
    for path, code, name, table in (
        ("toptier_agencies/", "abbreviation", "agency_name", places.AGENCIES),
        ("states/", "code", "name", places.STATES),
        ("countries/", "code", "name", places.COUNTRIES),
    ):
        rows = (await get_json(REFERENCES + path, {}))["results"]
        theirs = {(row[code], row[name].lower()) for row in rows}
        ours = {(row.code, row.name.lower()) for row in table.values()}
        print(f"{path} {len(rows)} names")
        if theirs != ours:
            problems.append(f"{path}: update places.py with {sorted(theirs ^ ours)}")


async def award_types() -> None:
    groups = await get_json(REFERENCES + "award_types/", {})
    theirs = {frozenset(group) for group in groups.values()}
    if theirs != {frozenset(kind.codes) for kind in KINDS.values()}:
        problems.append(f"the award types changed: {groups}")
    names = {code: name for group in groups.values() for code, name in group.items()}
    for kind, words in WORDS.items():
        for code in KINDS[kind].codes:
            name = names.get(code, "").lower()
            print(f"{kind} {code}: {name}")
            if not any(word in name for word in words):
                problems.append(f"{code}, {name!r}, is not one of the {kind}")


async def figures() -> None:
    year = {"start_year": 2025, "end_year": 2025}
    everything = (await tools.usaspending_get_awards(**year)).rows[0]
    # Read on 2026-12-24. Agencies still correct fiscal 2025, so allow 1%.
    expect("All awards, fiscal 2025", everything.total, 5_316_393_877_248, 0.01)
    parts = sum(getattr(everything, kind) for kind in KINDS)
    expect("  sum of the types", parts, everything.total, 1e-9)
    # The ranking filters by the code of each action. The yearly totals sort them in
    # another way, which client.TWO_SORTINGS explains, so compare the same codes.
    for kind in WORDS:
        ranked = await tools.usaspending_rank_awards("agency", 2025, award_type=kind)
        request = resolve_spending(
            None, None, None, "recipient", "fiscal_year", 2025, 2025
        )
        request.body["filters"]["award_type_codes"] = list(KINDS[kind].codes)
        [row] = (await post_json(request.url, request.body, TIMEOUT))["results"]
        # What the codes of the ranking bring, by the fields of the yearly totals.
        split = {k: row[KINDS[k].field] for k in KINDS if row[KINDS[k].field]}
        print(f"  the codes of {kind}: {split}")
        expect(f"  {kind} by agency", ranked.total, row["aggregated_amount"], 1e-6)
        print(f"    in the yearly totals: {getattr(everything, kind):,.2f}")
    for by in ("agency", "state", "country"):
        ranked = await tools.usaspending_rank_awards(by, 2025)
        print(f"  by {by}: {ranked.count}, first {ranked.rows[0]}")
        # The state list leaves out other countries.
        expect(f"  sum by {by}", ranked.total, everything.total, 0.02)

    for place in ({"country": "Ecuador"}, {"state": "Texas"}):
        for location in ("recipient", "place_of_performance"):
            result = await tools.usaspending_get_awards(
                **place, location=location, **year
            )
            by = await tools.usaspending_rank_awards(
                "agency", 2025, **place, location=location
            )
            expect(f"{place} {location}", by.total, result.rows[0].total, 1e-9)
            level = next(iter(place))
            places_ = await tools.usaspending_rank_awards(
                level, 2025, location=location, limit=100
            )
            found = [r.amount for r in places_.rows if r.name == place[level]]
            if found:
                expect("  in the ranking", found[0], result.rows[0].total, 1e-9)
            else:
                problems.append(f"{place} is not in the first 100")

    months = await tools.usaspending_get_awards(
        agency="NASA", frequency="month", **year
    )
    quarters = await tools.usaspending_get_awards(
        agency="NASA", frequency="quarter", **year
    )
    total = (await tools.usaspending_get_awards(agency="NASA", **year)).rows[0].total
    print([r.period for r in months.rows], [r.period for r in quarters.rows])
    expect("NASA by month", sum(r.total for r in months.rows), total, 1e-9)
    expect("NASA by quarter", sum(r.total for r in quarters.rows), total, 1e-9)

    newest = await tools.usaspending_get_awards(country="Ecuador", frequency="month")
    print(newest.rows[0], newest.citation, *newest.warnings, sep="\n")


async def main() -> None:
    await names()
    await award_types()
    await figures()
    jobs = [(t, a, language) for t, a in CASES for language in RUNNER]
    with ThreadPoolExecutor(3) as pool:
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
