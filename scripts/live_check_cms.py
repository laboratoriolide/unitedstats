"""Call CMS for real: the Medicare API, the Medicaid file, then the scripts.

States must add up to the nation, and known figures must agree with those that CMS
publishes elsewhere. Exits with an error if anything differs.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from unitedstats.answer_check.schemas import CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.calc.adjust import calc_per_person
from unitedstats.cms import medicaid, medicare
from unitedstats.cms.client import MEDICAID, MEDICARE, load_medicaid
from unitedstats.cms.constants import FIFTY_AND_DC, NATION
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE, fileEncoding = "UTF-8")\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got)
    if got != expected:
        problems.append(f"{label}: got {got}, expected {expected}")


def near(label: str, got: float | None, expected: float, share: float) -> None:
    print("    ", label, got, "against", expected)
    check(label, got is not None and abs(got - expected) <= share * expected)


def months_since(period: str) -> int:
    now = datetime.now(UTC)
    return (now.year - int(period[:4])) * 12 + now.month - int(period[5:7])


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    result = reproduce_code(tool, arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


async def check_medicare() -> str:
    result = await medicare.get_medicare()
    print(result.model_dump_json(indent=1, exclude={"rows"}))
    newest = result.rows[0].period
    check("the newest month of Medicare is recent", months_since(newest) <= 6)
    check("a month in each row", len(result.rows), 13)

    states = await medicare.get_medicare(["all states", "US"])
    check("places", len(states.rows), 57)
    check("all states fit in an answer", len(states.model_dump_json()) < 50_000)
    nation = next(r for r in states.rows if r.place == NATION)
    for name in ("beneficiaries", "medicare_advantage", "dual_eligible"):
        total = sum(getattr(r, name) or 0 for r in states.rows if r != nation)
        # The rest are people abroad.
        gap = getattr(nation, name) - total
        check(f"{name}: states below the nation by {gap:,}", 0 <= gap < 700_000)
    for row in states.rows:
        parts = [row.original_medicare or 0, row.medicare_advantage or 0]
        if sum(parts) != row.beneficiaries or (
            (row.aged or 0) + (row.disabled or 0) != row.beneficiaries
        ):
            check(f"{row.place}: the parts add up", False)

    # CMS Program Statistics, 2024, tables MDCR ENROLL AB 1, 2 and 41 of data.cms.gov.
    year = await medicare.get_medicare(["US", "Texas"], "year", "2024", "2024")
    us, texas = year.rows
    near("Medicare in 2024", us.beneficiaries, 67_994_979, 0.001)
    near("Medicare Advantage in 2024", us.medicare_advantage, 34_081_262, 0.001)
    near("aged in 2024", us.aged, 60_780_038, 0.001)
    near("in both programs in 2024", us.dual_eligible, 12_167_093, 0.001)
    near("Texas in 2024", texas.beneficiaries, 4_773_876, 0.001)
    near("Texas, Medicare Advantage", texas.medicare_advantage, 2_550_002, 0.001)

    first = await medicare.get_medicare(["all counties"], rank_by="beneficiaries")
    print([(r.place, r.beneficiaries) for r in first.rows[:3]])
    check("the largest county", first.rows[0].place, "Los Angeles County, California")
    county = await medicare.get_medicare(
        ["Doña Ana County, NM", "Fairfield County, CT"], "year", "2020", "2023"
    )
    check("county rows", len(county.rows), 6)
    check("a change of borders is said", "Fairfield" in " ".join(county.warnings))
    return newest


async def check_medicaid() -> str:
    file = await load_medicaid()
    print(file.url, "released", file.released)
    nation = file.places[NATION]
    newest = max(nation)
    check("the newest month of Medicaid is recent", months_since(newest) <= 8)
    check("the newest month is preliminary", "preliminary" in nation[newest])
    lacking = [s for s in FIFTY_AND_DC if newest not in file.places[s]]
    check("states without the newest month", lacking, [])
    for month, reports in sorted(nation.items()):
        for report, count in reports.items():
            if count.lacking:
                states = {s for names in count.lacking.values() for s in names}
                print("    ", month, report, "lacks", ", ".join(sorted(states)))
            figures = count.figures
            if month > "2017" and not count.lacking:
                parts = (figures["medicaid"] or 0) + (figures["chip"] or 0)
                if parts != figures["total"]:
                    check(f"{month} {report}: Medicaid and CHIP add up", parts)

    # CMS's snapshot and highlights for August 2026.
    result = await medicaid.get_medicaid(
        ["US", "AK", "CA"], "2026-08", "2026-08", "preliminary"
    )
    print(result.model_dump_json(indent=1))
    us, california, alaska = result.rows
    check("total in August 2026", us.total, 72_825_749)
    check("Medicaid", us.medicaid, 65_606_994)
    check("CHIP", us.chip, 7_218_755)
    check("children", us.children, 34_818_439)
    check("California", california.total, 11_631_146)
    check("Alaska", alaska.total, 197_491)
    states = await medicaid.get_medicaid(["all states"])
    check("states", len(states.rows), 51)
    check("all of them fit in an answer", len(states.model_dump_json()) < 50_000)
    return newest


async def check_answers() -> None:
    result = await check_answer(
        "In August 2026?",
        [
            CitedFigure(source="cms", series_id=s, period="2026-08", value=v, unit=u)
            for s, v, u in (
                ("medicaid-preliminary/total/United States", "72.8", "million people"),
                ("medicaid-preliminary/total/United States", "75.8", "million people"),
                ("medicare/beneficiaries/Texas", "5,044,340", "people"),
                ("medicare/medicare_advantage_percent/US", "51.1", "percent"),
            )
        ],
    )
    print(result.model_dump_json(indent=1, exclude={"provenance"}))
    check("confirmed", result.confirmed, [0, 2, 3])
    check("caught", [p.check for p in result.problems], ["value"])
    for series_id in ("medicare/beneficiaries/Texas", "medicaid-updated/total/Texas"):
        share = await calc_per_person("cms", series_id)
        print(share.figures, share.per_person_units)
        check("a share of the population", 0.05 < share.figures[-1].per_person < 0.4)


def same(rows: list[dict[str, str]], ours: list, names: list[str]) -> bool:
    def read(text: str) -> float | None:
        return None if text in ("", "NA") else float(text)

    theirs = {(r["place"], r["period"]): [read(r[n]) for n in names] for r in rows}
    return theirs == {(r.place, r.period): [getattr(r, n) for n in names] for r in ours}


async def check_scripts(month: str, medicaid_month: str) -> None:
    this_month = {"start": month, "end": month}
    for language in SAVE:
        for arguments in (
            {"places": ["US", "TX", "all counties in CT"], **this_month},
            {
                "places": ["Harris County, Texas", "Doña Ana, NM"],
                "frequency": "year",
                "start": "2022",
                "end": "2023",
            },
            {
                "places": ["all counties in Texas"],
                "rank_by": "medicare_advantage",
                "top": 5,
                **this_month,
            },
        ):
            rows = script_rows("cms_get_medicare_enrollment", arguments, language)
            tool = await medicare.get_medicare(**arguments)
            # Not the percent: R and Python can round a half in different ways.
            check(f"{language} {arguments}", same(rows, tool.rows, list(MEDICARE)))
        for arguments in (
            {"places": ["US", "TX"], "start": "2026-01", "end": medicaid_month},
            {"places": ["US", "CA"], "start": "2026-02", "end": "2026-03"}
            | {"report": "preliminary"},
        ):
            rows = script_rows("cms_get_medicaid_enrollment", arguments, language)
            found = await medicaid.get_medicaid(**arguments)
            names = [*MEDICAID, "preliminary_total"]
            check(f"{language} {arguments}", same(rows, found.rows, names))


async def main() -> None:
    month = await check_medicare()
    medicaid_month = await check_medicaid()
    await check_answers()
    await check_scripts(month, medicaid_month)
    if problems:
        sys.exit("\n".join(problems))


asyncio.run(main())
