"""Call the USDA Economic Research Service for real: the tools, then the scripts.

Fixed values are ones ERS printed on its pages of December 2026 and does not revise
(food security, past yearly price changes) or that are checked while that release is
the newest. The rest must agree with each other and with the scripts. Exits with an
error if anything differs.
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
from unitedstats.ers import farm, food, security
from unitedstats.ers.constants import FARM_HEADLINES
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
problems: list[str] = []


def check(label: str, got: object, expected: object = True) -> None:
    print("ok  " if got == expected else "FAIL", label, got)
    if got != expected:
        problems.append(f"{label}: got {got}, expected {expected}")


def script_rows(tool: str, arguments: dict, language: str) -> list[dict[str, str]]:
    result = reproduce_code(tool, arguments, language)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(result.scripts[0].code + SAVE[language], encoding="utf-8")
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv", encoding="utf-8") as file:
            return list(csv.DictReader(file))


async def check_food() -> None:
    today = datetime.now(UTC).date()
    for stage, count in (("consumer", 22), ("producer", 16)):
        result = await food.get_prices(stage=stage, start_year=1974)
        print(stage, "updated", result.released, "next", result.next_release)
        check(f"{stage} items", len(result.items), count)
        for price in result.items:
            print(
                "    ",
                price.item,
                price.latest.month,
                price.latest.from_year_earlier,
                [(f.year, f.midpoint) for f in price.forecasts],
                price.annual[0],
            )
            # A producer item can lack a year; every item must have its history.
            check(f"{price.item} has its history", len(price.annual) >= 25)
            for f in price.forecasts:
                inside = f.lower_bound <= f.midpoint <= f.upper_bound
                check(f"{price.item} {f.year} midpoint is inside", inside)
        year, month = map(int, result.items[0].latest.month.split("-"))
        age = (today.year - year) * 12 + today.month - month
        check(f"{stage} is recent", age <= 3)
        check(f"{stage} has its dates", bool(result.released and result.next_release))
    eggs = await food.get_prices(["eggs"], start_year=2024, end_year=2025)
    check("eggs in 2025", eggs.items[0].annual[0].percent_change, 21.9)

    past = await food.get_past_forecasts("All food", 2025)
    print([(f.made, f.midpoint) for f in past.forecasts], past.actual)
    check("all food in 2025", past.actual, 2.9)
    check("forecasts of 2025", len(past.forecasts) > 13)
    names: tuple[food.Stage, ...] = ("consumer", "producer")
    for stage in names:
        file = await food._file(food.FORECAST_FILES, stage)
        wrong, lacking = set(), set()
        for year in range(2003, today.year + 1):
            parsed = food.parse_forecasts(file.content, year)
            check(f"{stage} forecasts of {year}", any(parsed.values()))
            each = [(m, b) for i in parsed.values() for m, b in i.items()]
            wrong |= {m for m, b in each if b and b.mislabelled}
            lacking |= {(m, year) for m, b in each if b is None}
        print(stage, "months with wrong labels", sorted(wrong))
        print(stage, "months that lack a value", sorted(lacking))
        for month, year in sorted(lacking)[:3]:
            made = [str(int(month[5:])), month[:4], str(year)]
            print([r for r in food._rows(file.content) if r[1:4] == made][:6])
    current = await food.get_prices(["All food"])
    newest = current.items[0].forecasts[-1]
    same = (await food.get_past_forecasts("All food", newest.year)).forecasts[0]
    check("the two forecast files agree", same.midpoint, newest.midpoint)


async def check_farm() -> None:
    _, catalogue = await farm._load()
    print(len(catalogue.series), "series, estimates to", catalogue.last_estimate)
    check("farm series", len(catalogue.series) > 350)
    check("headlines", set(FARM_HEADLINES) <= set(catalogue.series))
    for query in ("", "corn", "government payments", "fertilizer", "farm debt"):
        found = await farm.search(query)
        print(query, [(m.series_id, m.title) for m in found.matches[:4]])
    ids = ["FIANTFI--P", "CRAAC--VAP", "CRACO--VAP", "CRALV--VAP"]
    ids += ["FAAFA--EXP", "FDAFD--EXP", "FEAFE--EXP", "RTAPROP--P"]
    result = await farm.get_series(ids, None, 2015)
    print(result.citation, result.warnings)
    values = {
        (s.series_id, o.year): o.value for s in result.series for o in s.observations
    }
    for year in sorted({y for _, y in values}):
        income, total, crops, animals, assets, debt, equity, margin = (
            values[name, year] for name in ids
        )
        check(f"{year} receipts add up", abs(crops + animals - total) < 5)
        check(f"{year} equity is assets less debt", abs(assets - debt - equity) < 5)
        check(f"{year} margin is a ratio", abs(margin) < 1)
        print("    net farm income", income)
    ranking = await farm.get_series(["CRAAC--VAP"], ["all states"])
    print([(s.place, s.observations[0]) for s in ranking.series[:3]])
    check("states", len(ranking.series), 50)
    year = ranking.series[0].observations[0].year
    total = sum(s.observations[0].value for s in ranking.series)
    check("states add up to the nation", abs(total / values[ids[1], year] - 1) < 1e-4)
    if result.released == "2026-12-02":
        real = await farm.get_series(ids[:1], None, 2025, 2026, True)
        now, before = (o.value for o in real.series[0].observations)
        check("net farm income in 2026", values[ids[0], 2026], 143_577_781)
        check("its real change", round((now / before - 1) * 100, 1), -14.8)


async def check_security() -> None:
    national = await security.get_security()
    by_year = {r.period: r.food_insecure_percent for r in national.rows}
    print(by_year)
    check("2024", by_year["2024"], 13.7)
    check("2001", by_year["2001"], 10.7)
    check("no year is missing", len(by_year), 24)
    _, tables = await security._load()
    groups = {r.group for r in tables.national if r.period == "2024"}
    print("\n".join(sorted(groups)))
    for group in ("with children", "Black", "outside metropolitan", "children"):
        found = await security.get_security(group=group, start_year=2024)
        print(group, [(r.group, r.food_insecure_percent) for r in found.rows])
    states = await security.get_security(["all states"])
    check("states and the nation", len(states.rows), 52)
    texas = next(r for r in states.rows if r.place == "Texas")
    check("Texas", (texas.food_insecure_percent, texas.period), (17.6, "2022-2024"))
    check("its margin", texas.food_insecure_margin_of_error, 1.01)
    print(states.citation)


async def check_answers() -> None:
    cited = [
        ("food/consumer/Eggs", "2025", "21.9", None),
        ("food/consumer/Eggs", "2025", "12.9", "value"),
        ("security/food_insecure/US", "2024", "13.7", None),
        ("security/very_low/Texas", "2022-2024", "6.6", None),
        ("security/food_insecure/Texas", "2022-2024", "13.3", "value"),
    ]
    result = await check_answer(
        "In 2024, 2025?",
        [
            CitedFigure(source="ers", series_id=s, period=p, value=v)
            for s, p, v, _ in cited
        ],
    )
    wrong = {p.figure: p.check for p in result.problems}
    check("check_answer", [wrong.get(i) for i in range(5)], [c[3] for c in cited])


async def check_scripts() -> None:
    farm_arguments = {
        "series_ids": ["FIANTFI--P", "EXAPE--INP"],
        "places": ["United States", "Texas"],
        "start_year": 1950,
    }
    farm_values = {
        (s.series_id, s.place, o.year, o.value)
        for s in (await farm.get_series(**farm_arguments)).series
        for o in s.observations
    }
    egg_arguments = {"item": "eggs", "year": 2025}
    eggs = {
        (f.made, f.midpoint)
        for f in (await food.get_past_forecasts(**egg_arguments)).forecasts
    }
    beef = (await food.get_prices(["beef"])).items[0]
    texas = (await security.get_security(["Texas"], None, 2001)).rows
    insecure = {(r.period, r.food_insecure_percent) for r in texas if r.place != "US"}
    for language in RUNNER:
        rows = script_rows("ers_get_farm_finances", farm_arguments, language)
        places = {"US": "United States", "TX": "Texas"}
        got = {
            (r["series"], places[r["state"]], int(r["year"]), float(r["value"]))
            for r in rows
        }
        # The tool stops at the last year with state figures; the script does not.
        last = max(y for _, _, y, _ in farm_values)
        got = {row for row in got if row[2] <= last}
        check(f"{language} farm script", got == farm_values)
        check(f"{language} farm units", {r["unit"] for r in rows}, {"$1,000"})

        rows = script_rows("ers_get_food_price_forecasts", egg_arguments, language)
        got = {
            (f"{r['year_made']}-{int(r['month_made']):02}", float(r["percent"]))
            for r in rows
            if r["bound"] == "midpoint"
        }
        check(f"{language} forecast script", sorted(got ^ eggs), [])

        rows = script_rows("ers_get_food_prices", {"items": ["beef"]}, language)
        found = {r["measure"].partition(" ")[0]: r["percent"] for r in rows}
        check(
            f"{language} price script",
            float(found["Year-over-year"]),
            beef.latest.from_year_earlier,
        )

        rows = script_rows("ers_get_food_security", {"places": ["Texas"]}, language)
        got = {
            (
                r["Year"].replace("\N{EN DASH}", "-"),
                round(float(r["Food insecurity prevalence"]), 1),
            )
            for r in rows
        }
        check(f"{language} security script", got <= insecure and len(got) > 15)
        rows = script_rows("ers_get_food_security", {}, language)
        check(f"{language} national security script", len(rows) > 600)


async def main() -> None:
    await check_food()
    await check_farm()
    await check_security()
    await check_answers()
    await check_scripts()
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
