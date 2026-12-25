"""Call data.cdc.gov for real: the tools, then the scripts reproduce_code writes.

It compares the tools with figures CDC printed in its reports, checks that states add
up to the nation and that every name the tools accept exists, and compares what the
Python and R scripts return with the tools. It exits with an error if anything differs.
"""

import asyncio
import csv
import math
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from typing import get_args

from unitedstats.cdc import client, constants, life, life_tables, tools
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
CASES = [
    ("cdc_get_birth_rates", {"topics": ["Teen Birth Rates"], "races": ["Hispanic"]}),
    ("cdc_get_death_rates", {"causes": ["All causes", "Drug overdose"]}),
    ("cdc_get_death_rates", {"span": "1-month", "start": "2019-01"}),
    ("cdc_get_infant_maternal_mortality", {}),
    ("cdc_get_infant_maternal_mortality", {"kind": "maternal", "start": "2026-01"}),
    ("cdc_get_birth_death_counts", {"states": ["Texas", "Puerto Rico"]}),
    ("cdc_get_deaths", {"states": ["Alaska", "New York"], "start": "2020-01"}),
    ("cdc_get_deaths", {"frequency": "year"}),
    ("cdc_get_state_death_rates", {"causes": ["Suicide", "HIV disease"]}),
    ("cdc_get_leading_causes", {"states": ["Texas"], "start": "1999"}),
    ("cdc_get_life_expectancy", {"start": "1900"}),
    ("cdc_get_life_expectancy", {"start": "2020"}),
    ("cdc_get_state_life_expectancy", {}),
    (
        "cdc_get_state_life_expectancy",
        {"states": ["Texas", "United States"], "sexes": ["Male"], "start": "2018"},
    ),
]
STATES = list(constants.STATES)
problems: list[str] = []


def expect(what: str, found: float | None, wanted: float, tolerance: float) -> None:
    print(f"{what}: {found}")
    if found is None or abs(found - wanted) > tolerance:
        problems.append(f"{what} is {found}, not {wanted}")


def check(what: str, holds: bool) -> None:
    print("ok  " if holds else "FAIL", what)
    if not holds:
        problems.append(what)


async def published() -> None:
    """Provisional figures move a little after a report, so they have a tolerance."""
    december = {"start": "2025-12", "end": "2025-12"}
    # Births: Provisional Data for 2025, cdc.gov/nchs/data/vsrr/vsrr043.pdf
    rows = (await tools.cdc_get_birth_rates(**december)).rows
    expect("General fertility rate, 2025", rows[0].rate, 53.1, 0.3)
    rows = (
        await tools.cdc_get_birth_rates(topics=["Preterm Birth Rates"], **december)
    ).rows
    rates = {r.indicator: r.rate for r in rows}
    expect("Preterm births, 2025", rates.get("Total preterm (<37 weeks)"), 10.41, 0.05)
    # Deaths in 2025, cdc.gov/nchs/blog, July 2026.
    rows = (await tools.cdc_get_death_rates(**december)).rows
    expect("Death rate, 2025", rows[0].rate, 689.2, 3)
    rows = (await tools.cdc_get_deaths(frequency="year", start="2025", end="2025")).rows
    # The report counts residents, and this dataset everyone who died in the country.
    expect("Deaths, 2025", rows[0].deaths, 3_094_593, 31_000)
    # Final figures: Deaths, Final Data for 2017.
    rows = (await tools.cdc_get_leading_causes(causes=["All causes"])).rows
    expect("Deaths, 2017", rows[0].deaths, 2_813_503, 0)


async def adds_up() -> None:
    year = {"frequency": "year", "start": "2025", "end": "2025"}
    nation = (await tools.cdc_get_deaths(**year)).rows[0].deaths
    rows = (await tools.cdc_get_deaths(states=STATES, **year)).rows
    check("51 states and New York City", len(rows) == 52)
    expect("Deaths of the states, 2025", sum(r.deaths or 0 for r in rows), nation, 0)

    # New York's births leave out New York City, which has about 8,000 a month. If this
    # fails, CDC may have added them: then remove the warning in cdc/counts.py.
    for measure, missing in (("births", 8000), ("deaths", 0)):
        month = {"measure": measure, "start": "2023-08", "end": "2023-08"}
        nation = (await tools.cdc_get_birth_death_counts(**month)).rows[0].count
        rows = (await tools.cdc_get_birth_death_counts(states=STATES, **month)).rows
        check(f"{measure} have 51 states", len(rows) == 51)
        total = sum(r.count or 0 for r in rows)
        expect(f"{measure} of the states, August 2023", total, nation - missing, 1000)


async def names_exist() -> None:
    month = {"start": "2025-12", "end": "2025-12"}
    for tool, argument, choices, field in (
        ("cdc_get_birth_rates", "topics", constants.BirthTopic, "topic"),
        ("cdc_get_birth_rates", "races", constants.Race, "race"),
        ("cdc_get_death_rates", "causes", constants.Cause, "indicator"),
    ):
        wanted = set(get_args(choices))
        rows = (await getattr(tools, tool)(**{argument: list(wanted)}, **month)).rows
        check(
            f"every one of the {argument}", {getattr(r, field) for r in rows} == wanted
        )
    causes = list(get_args(constants.Cause))
    rows = (await tools.cdc_get_state_death_rates(["Texas"], causes)).rows
    check("every cause by state", {r.cause for r in rows} == set(causes))
    rows = (await tools.cdc_get_state_death_rates()).rows
    check("a rate for every state", len([r for r in rows if r.rate]) == 52)
    rows = (await tools.cdc_get_leading_causes(states=["Texas"])).rows
    check(
        "every final cause",
        {r.cause for r in rows} == set(get_args(constants.FinalCause)),
    )


async def life_expectancy() -> None:
    rows = (await tools.cdc_get_life_expectancy(start="1900")).rows
    check("life expectancy since 1900", len(rows) == 3 * (life.LAST_NATION - 1899))
    check("no year is empty", all(r.life_expectancy for r in rows))
    found = {(r.year, r.sex): r.life_expectancy for r in rows}
    # United States Life Tables, table 19, cdc.gov/nchs/data/nvsr/nvsr75/nvsr75-05.pdf
    expect("Life expectancy, 1900", found["1900", "Both sexes"], 47.3, 0)
    expect("Life expectancy of women, 2017", found["2017", "Female"], 81.1, 0)

    # The copies against the years data.cdc.gov also has.
    nation = client.Request(constants.LIFE_NATION, {"race": ["All Races"]})
    datasets = [
        (2018, nation, "average_life_expectancy"),
        *(
            (
                year,
                client.Request(
                    constants.LIFE_STATES[year], {"state": [constants.NATION]}
                ),
                constants.LIFE_STATES[year].fields[2],
            )
            for year in (2018, 2019, 2020)
        ),
    ]
    for year, request, figure in datasets:
        raw = (await client.fetch(request)).rows
        rows = {
            r["sex"]: r[figure] for r in raw if r.get("year", str(year)) == str(year)
        }
        both = rows.get("Total", rows.get("Both Sexes"))
        values = tuple(float(v) for v in (both, rows["Male"], rows["Female"]))
        check(
            f"copy of {year} matches {request.dataset.code}: {values}",
            values == life_tables.NATION_YEARS[year],
        )

    rows = (
        await tools.cdc_get_state_life_expectancy(None, list(life.SEXES), "2018")
    ).rows
    years = range(life.FIRST_STATES, life.LAST_STATES + 1)
    check("52 places, 3 sexes, every year", len(rows) == 52 * 3 * len(years))
    states = [r for r in rows if r.state != constants.NATION]
    check("every state has an error", all(r.standard_error for r in states))
    texas = {(r.year, r.sex): r.life_expectancy for r in rows if r.state == "Texas"}
    # U.S. State Life Tables, 2021, table A.
    expect("Texas, 2021", texas["2021", "Both sexes"], 75.4, 0)

    # The nation's come out by January, two years later. The states' take longer.
    today = datetime.now(UTC).date()
    due = today.year - 2 if today.month >= 3 else today.year - 3
    check(f"copied through {due}: see cdc/life_tables.py", life.LAST_NATION >= due)
    check(f"states copied through {due - 1}", life.LAST_STATES >= due - 1)


async def is_recent() -> None:
    today = datetime.now(UTC).date()
    for tool, days in (
        ("cdc_get_birth_rates", 200),
        ("cdc_get_death_rates", 260),
        ("cdc_get_deaths", 60),
    ):
        row = (await getattr(tools, tool)()).rows[0]
        period = getattr(row, "month", None) or row.period
        age = (today - date.fromisoformat(f"{period}-01")).days
        check(f"{tool} is recent: {period}", age < days)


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
    if value is None:
        return text == "NA"
    if isinstance(value, str):
        # One dataset writes the states in capitals.
        return text.lower() == value.lower()
    return math.isclose(float(text), value, rel_tol=1e-12)


async def scripts() -> None:
    jobs = [(t, a, language) for t, a in CASES for language in RUNNER]
    with ThreadPoolExecutor(4) as pool:
        outputs = list(pool.map(lambda job: script_rows(*job), jobs))
    for (tool, arguments, language), rows in zip(jobs, outputs, strict=True):
        wanted = [
            r.model_dump() for r in (await getattr(tools, tool)(**arguments)).rows
        ]
        check(
            f"{language} script of {tool} {arguments}: {len(rows)} rows",
            len(rows) == len(wanted)
            and all(
                same(text, tool_row[name])
                for row, tool_row in zip(rows, wanted, strict=True)
                for name, text in row.items()
            ),
        )


async def main() -> None:
    for step in (
        published,
        adds_up,
        names_exist,
        life_expectancy,
        is_recent,
        scripts,
    ):
        await step()
    if problems:
        sys.exit("FAILED:\n" + "\n".join(problems))
    print("OK")


asyncio.run(main())
