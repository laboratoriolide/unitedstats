"""Run the calc_ tools that read their inputs on the agencies' real data.

The results are compared with figures BLS and Census publish themselves, and one series
of each kind goes through the tools. The scripts of reproduce_code must give what the
tools give, and check_answer must confirm it. It makes about 15 of the 25 daily BLS
queries.
"""

import asyncio
import csv
import math
import subprocess
import sys
import tempfile
from pathlib import Path

from unitedstats.answer_check.schemas import Calculation, CitedFigure
from unitedstats.answer_check.tools import check_answer
from unitedstats.calc.adjust import calc_per_person, calc_real_values
from unitedstats.calc.survey import calc_acs_total
from unitedstats.census import acs
from unitedstats.reproduce.tools import reproduce_code

problems: list[str] = []


def check(what: str, found: object, expected: object) -> None:
    good = found == expected
    print("ok  " if good else "FAIL", what, found)
    if not good:
        problems.append(f"{what}: found {found}, expected {expected}")


async def real_earnings() -> None:
    """bls.gov/news.release/archives/realer_12102026.htm, read on 2026-12-25."""
    result = await calc_real_values("bls", "CES0500000003", ["2025-11", "2026-11"])
    change = result.change
    print(result.model_dump_json(indent=2))
    # BLS can revise the two months, so these may move by a tenth or a cent.
    in_1982 = [f.published / f.price_index * 100 for f in result.figures]
    for name, found, printed, margin in (
        ("real earnings, November 2025", in_1982[0], 11.38, 0.03),
        ("real earnings, November 2026", in_1982[1], 11.30, 0.03),
        ("real change", change.real_percent, -0.7, 0.2),
        ("change in prices", change.prices_percent, 3.7, 0.2),
    ):
        check(f"{name}: {found:.2f}", abs(found - printed) <= margin, True)


async def sums_of_counties() -> None:
    """The counties of a state add up to what Census publishes for the state."""
    texas = ["all counties in Texas"]
    result = await calc_acs_total(
        ["B17001_002"], texas, None, "5-year", ["B17001_001"], None
    )
    published = await acs.get_acs(["B17001_002"], ["Texas"], None, "5-year")
    state = published.observations[0]
    print("     Texas:", state, result.total, result.ratio)
    check("counties of Texas", len(result.inputs), 254)
    check("poor people in Texas", result.total.estimate, state.estimate)
    # The formula is approximate, so its margin is only near the published one.
    size = result.total.margin_of_error / state.margin_of_error
    check(f"margin over the published one: {size:.2f}", 0.3 < size < 3, True)

    three = [f"{c} County, Texas" for c in ("Harris", "Dallas", "Travis")]
    result = await calc_acs_total(["B17001_002"], three, of_variables=["B17001_001"])
    print(result.model_dump_json(indent=2, exclude={"provenance"}))
    check("three counties", len(result.inputs), 3)
    check("a margin", bool(result.ratio and result.ratio.margin_of_error), True)

    parts = ["B17001_003", "B17001_017"]
    by_sex = await calc_acs_total(parts, ["Texas"])
    whole = (await acs.get_acs(["B17001_002"], ["Texas"], None, "1-year")).observations
    check("men and women", by_sex.total.estimate, whole[0].estimate)
    print("     margins:", by_sex.total.margin_of_error, whole[0].margin_of_error)


REAL = [
    ("bls", "CES0500000003", ["2019", "latest"], {}),
    ("bls", "CES0500000003", ["2024", "2025"], {"price_index": "C-CPI-U"}),
    ("treasury", "debt/total", ["FY2020", "latest"], {}),
    ("census", "acs1/B19013_001/Texas", ["2021", "2025"], {}),
    (
        "census",
        "saipe/median_household_income/Starr County, Texas",
        ["2015", "2025"],
        {},
    ),
    ("census", "trade/exports/Ecuador", ["2024", "2025"], {}),
    ("fhfa", "purchase-only/TX", ["2020-Q1", "latest"], {}),
    ("irs", "income/wages/amount/Texas", ["2020", "latest"], {"dollars_of": "2025"}),
]
PER_PERSON = [
    ("treasury", "debt/total", None, {}),
    ("treasury", "budget/outlays", ["FY2020", "FY2026"], {"dollars_of": "latest"}),
    ("usaspending", "total/state/Texas", ["FY2025"], {}),
    ("census", "population/births/Texas", ["2026"], {"people": 1000}),
    ("cdc", "births/Texas", ["2024-06"], {"people": 1000}),
    ("dhs", "permanent_residents/Ecuador", None, {"people": 100_000}),
    ("fdic", "deposits/Miami-Dade, Florida", ["2025"], {}),
    ("fdic", "deposits/Florida", ["2025"], {}),
    ("bls", "CES0000000001", None, {}),
    ("frb", "DTCTL.M", None, {}),
]


async def every_kind() -> None:
    for tool, cases in ((calc_real_values, REAL), (calc_per_person, PER_PERSON)):
        for source, series_id, periods, more in cases:
            name = f"{tool.__name__} {series_id}"
            try:
                result = await tool(source, series_id, periods, **more)
            except ValueError as exc:
                problems.append(f"{name}: {exc}")
                print("FAIL", name, exc)
                continue
            print(f"\n{name}: {result.units}; {result.per_person_units}")
            for figure in result.figures:
                print("    ", figure.model_dump(exclude_none=True))
            print(
                "    ", result.change, result.formula, *result.warnings, sep="\n     "
            )
            print("    ", *result.citations, sep="\n     ")
            print("     place:", result.place)
            if "Miami" in series_id:
                check("the county's own people", result.place[:10], "Miami-Dade")
                people = result.figures[0].population
                check("and not the state's", 2e6 < people < 4e6, True)
            if not all(f.real or f.per_person for f in result.figures):
                problems.append(f"{name} has an empty result")


SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    code = reproduce_code(tool, arguments, language).scripts[0].code
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


def same(text: str, value: float | None) -> bool:
    if value is None or text == "NA":
        return value is None and text == "NA"
    return math.isclose(float(text), value, rel_tol=1e-9)


# Only the first two need BLS.
SCRIPTS = [
    (calc_real_values, "bls", "CES0500000003", ["2019", "2026-11"], "real"),
    (calc_real_values, "census", "acs1/B19013_001/Texas", ["2021", "2025"], "real"),
    (
        calc_real_values,
        "census",
        "saipe/median_household_income/Starr County, Texas",
        ["2015", "2025"],
        "real",
    ),
    (calc_per_person, "treasury", "debt/total", ["FY2020", "2026-11"], "per_person"),
    (calc_per_person, "usaspending", "total/state/Texas", ["FY2025"], "per_person"),
    (calc_per_person, "census", "trade/imports/Ecuador", ["2025"], "per_person"),
]


async def confirmed(
    tool: str, arguments: dict, value: float, period: str, **more: object
) -> None:
    figure = CitedFigure(
        calculation=Calculation(tool=tool, arguments=arguments),
        value=f"{value:.2f}",
        period=period,
        **more,
    )
    wrong = figure.model_copy(update={"value": f"{value * 1.1:.2f}"})
    result = await check_answer("How much is it?", [figure, wrong])
    found = (result.confirmed, sorted({p.figure for p in result.problems}))
    check(f"check_answer on {tool}", found, ([0], [1]))


async def scripts_and_checks() -> None:
    for tool, source, series_id, periods, column in SCRIPTS:
        arguments = {"source": source, "series_id": series_id, "periods": periods}
        result = await tool(**arguments)
        for_script = dict(arguments)
        if result.population_vintage:
            for_script["vintage"] = result.population_vintage
        for language in RUNNER:
            rows = script_rows(tool.__name__, for_script, language)
            good = [
                row["period"] == figure.period
                and same(row[column], getattr(figure, column))
                for row, figure in zip(rows, result.figures, strict=True)
            ]
            check(f"{series_id}, {language} script", all(good), True)
        last = result.figures[-1]
        await confirmed(tool.__name__, arguments, getattr(last, column), last.period)

    three = [f"{c} County, Texas" for c in ("Harris", "Dallas", "Travis")]
    arguments = {
        "variables": ["B17001_002"],
        "geographies": three,
        "year": 2025,
        "of_variables": ["B17001_001"],
    }
    result = await calc_acs_total(**arguments)
    for language in RUNNER:
        rows = script_rows("calc_acs_total", arguments, language)
        good = [
            same(row["estimate"], getattr(result, row["result"]).estimate)
            and same(
                row["margin_of_error"], getattr(result, row["result"]).margin_of_error
            )
            for row in rows
        ]
        check(f"three counties, {language} script", good, [True] * 3)
    percent = 100 * result.ratio.estimate
    await confirmed("calc_acs_total", arguments, percent, "2025", unit="percent")


async def main() -> None:
    await real_earnings()
    await sums_of_counties()
    await every_kind()
    await scripts_and_checks()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
