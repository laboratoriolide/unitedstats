"""Run the calc_ tools that read their inputs on the agencies' real data.

The results are compared with figures BLS and Census publish themselves, and one series
of each kind goes through the tools. It makes about ten of the 25 daily BLS queries.
"""

import asyncio
import sys

from unitedstats.calc.adjust import calc_per_person, calc_real_values
from unitedstats.calc.survey import calc_acs_total
from unitedstats.census import acs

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


async def main() -> None:
    await real_earnings()
    await sums_of_counties()
    await every_kind()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
