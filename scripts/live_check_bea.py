"""Read figures with the BEA tools, then run the scripts reproduce_code writes.

The unit tests only prove the code handles the replies we expect. This exits with an
error if a script disagrees with a tool or a known figure has moved. It needs
BEA_API_KEY and makes about ten requests.
"""

import asyncio
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

from unitedstats.bea import tools
from unitedstats.reproduce.tools import reproduce_code

SAVE = {
    "python": '\ndata.write_csv("out.csv", null_value="NA")\n',
    "r": '\nwrite.csv(data, "out.csv", row.names = FALSE)\n',
}
RUNNER = {"python": sys.executable, "r": "Rscript"}
GDP = {"table": "T10101", "lines": [1], "last_n": 4}
IOWA = {"table": "SARPI", "line": 1, "states": ["Iowa"], "percent_change": True}
PRICES = {"table": "SARPP", "line": 1}


def script_values(tool: str, arguments: dict, language: str) -> list:
    code = reproduce_code(tool, arguments, language).scripts[0].code
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "script"
        path.write_text(code + SAVE[language])
        subprocess.run([RUNNER[language], str(path)], cwd=folder, check=True)
        with open(Path(folder) / "out.csv") as file:
            return sorted(
                (r.get("area") or r["line"], r["period"], float(r["value"]))
                for r in csv.DictReader(file)
            )


async def main() -> None:
    gdp = await tools.bea_get_table(**GDP)
    iowa = await tools.bea_get_state_data(**IOWA)
    prices = await tools.bea_get_state_data(**PRICES)
    for result in (gdp, iowa, prices):
        print(result.model_dump_json(indent=1))
    for table in ("T20804", "T20600", "SARPP"):
        lines = (await tools.bea_list_lines(table)).lines
        print(table, [(x.line, x.label) for x in lines])

    quarterly = await tools.bea_get_state_data("SQGDP11", 1, states=["US"])
    monthly = await tools.bea_get_table("T20804", lines=[1, 25], frequency="M")
    print(quarterly.model_dump_json(indent=1), monthly.model_dump_json(indent=1))
    states = [a for a in prices.areas if a.area != "United States"]
    # 2025 figures and the 2026-Q3 third estimate, read on bea.gov in December 2026.
    # BEA revises them, so a difference after a later release is not a fault.
    known = {
        "GDP growth 2026-Q3": (
            {o.period: o.value for o in gdp.series[0].observations}.get("2026-Q3"),
            4.3,
        ),
        "Iowa real income change": (iowa.areas[0].observations[0].percent_change, -0.6),
        "State table, US growth 2026-Q3": (
            {o.period: o.value for o in quarterly.areas[0].observations}.get("2026-Q3"),
            4.3,
        ),
        "Areas ranked": (len(prices.areas), 52),
        "Highest prices": (states[0].area, "California"),
        "Lowest prices": (states[-1].area, "Arkansas"),
    }
    problems = [
        f"{k}: {got}, not {want}" for k, (got, want) in known.items() if got != want
    ]

    expected = {
        "bea_get_table": (
            GDP,
            [("1", o.period, o.value) for o in gdp.series[0].observations],
        ),
        "bea_get_state_data": (
            PRICES,
            [(a.area, o.period, o.value) for a in prices.areas for o in a.observations],
        ),
    }
    for tool, (arguments, values) in expected.items():
        for language in RUNNER:
            if script_values(tool, arguments, language) != sorted(values):
                problems.append(f"the {language} script disagrees with {tool}")
    if problems:
        sys.exit("FAILED: " + "; ".join(problems))
    print("OK")


asyncio.run(main())
