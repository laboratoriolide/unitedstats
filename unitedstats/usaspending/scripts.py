"""Python and R scripts for the USAspending tools.

Each script sends the tool's own request. Its body holds only dates, codes and names
from the lists in places.py, never a caller's text.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.reproduce.schemas import ReproductionCode, Script
from unitedstats.usaspending.client import (
    UNITS,
    Request,
    rank_warnings,
    resolve_rank,
    resolve_spending,
    spending_warnings,
)
from unitedstats.usaspending.constants import (
    KINDS,
    AwardType,
    Frequency,
    Location,
    RankBy,
)

STRICT = ConfigDict(extra="forbid")

PYTHON = """\
{header}
# 0. Setup ----

import json
import urllib.request
from pathlib import Path

import polars as pl

URL = "{url}"
BODY = r'''
{body}
'''

# 1. Fetch, keeping the raw reply ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(
    URL,
    data=BODY.encode(),
    headers={{"Content-Type": "application/json", "User-Agent": "unitedstats-script"}},
)
with urllib.request.urlopen(request, timeout=300) as response:
    raw = response.read()
(raw_dir / "usaspending.json").write_bytes(raw)

# 2. Prepare ----

{prepare}
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

url <- "{url}"
body <- r"---(
{body}
)---"

# 1. Fetch, keeping the raw reply ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_body_raw(body, type = "application/json") |>
  req_timeout(300) |>
  req_perform(path = "data/raw/usaspending.json")

# 2. Prepare ----

{prepare}
print(data)
"""


def _code(
    tool: str,
    title: str,
    request: Request,
    python: str,
    r: str,
    warnings: list[str],
) -> ReproductionCode:
    header = (
        f"# {title}\n"
        f"# {request.scope}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: U.S. Department of the Treasury, USAspending.gov\n"
        "# Output: `data`, and the raw reply in data/raw/\n"
    )
    body = json.dumps(request.body, indent=2)
    return ReproductionCode(
        tool=tool,
        source_url=request.url,
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(
                    header=header, url=request.url, body=body, prepare=python.strip()
                ),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=R.format(
                    header=header, url=request.url, body=body, prepare=r.strip()
                ),
                packages=["dplyr", "httr2", "jsonlite"],
            ),
        ],
        notes=[
            f"Units: {UNITS}.",
            *warnings,
            (
                "A later run can return other figures: agencies add and correct awards "
                "every day."
            ),
        ],
    )


PERIOD_PYTHON = {
    "fiscal_year": """\
def period(time):
    return f"FY{time['fiscal_year']}"
""",
    "quarter": """\
def period(time):
    return f"FY{time['fiscal_year']} Q{time['quarter']}"
""",
    "month": """\
def period(time):
    # Fiscal month 1 is October of the year before.
    year, month = int(time["fiscal_year"]), int(time["month"])
    return f"{year - 1}-{month + 9}" if month <= 3 else f"{year}-{month - 3:02d}"
""",
}
PERIOD_R = {
    "fiscal_year": """\
    period = paste0("FY", time_period.fiscal_year),""",
    "quarter": """\
    period = paste0("FY", time_period.fiscal_year, " Q", time_period.quarter),""",
    "month": """\
    # Fiscal month 1 is October of the year before.
    period = sprintf(
      "%d-%02d",
      as.integer(time_period.fiscal_year) - (as.integer(time_period.month) <= 3),
      (as.integer(time_period.month) + 8L) %% 12L + 1L
    ),""",
}


@validate_call(config=STRICT)
def awards_scripts(
    agency: str | None = None,
    state: str | None = None,
    country: str | None = None,
    location: Location = "place_of_performance",
    frequency: Frequency = "fiscal_year",
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    request = resolve_spending(
        agency, state, country, location, frequency, start_year, end_year
    )
    fields = {"total": "aggregated_amount"} | {n: k.field for n, k in KINDS.items()}
    names = "".join(f'    "{name}": "{field}",\n' for name, field in fields.items())
    python = (
        PERIOD_PYTHON[frequency]
        + f"\n\nNAMES = {{\n{names}}}\n"
        + 'rows = json.loads(raw)["results"]\n'
        "data = pl.DataFrame(\n"
        "    [\n"
        '        {"period": period(row["time_period"])}\n'
        "        | {name: float(row[field]) for name, field in NAMES.items()}\n"
        "        for row in rows\n"
        "    ]\n"
        ").reverse()"
    )
    columns = ",\n".join(f"    {name} = {field}" for name, field in fields.items())
    r = (
        'data <- fromJSON("data/raw/usaspending.json", flatten = TRUE)$results |>\n'
        "  as_tibble() |>\n"
        f"  transmute(\n{PERIOD_R[frequency]}\n{columns}\n  ) |>\n"
        "  slice(rev(row_number()))"
    )
    return _code(
        "usaspending_get_awards",
        "U.S. federal awards",
        request,
        python,
        r,
        spending_warnings(request, agency, state, country, location),
    )


@validate_call(config=STRICT)
def rank_scripts(
    by: RankBy,
    fiscal_year: int | None = None,
    agency: str | None = None,
    state: str | None = None,
    country: str | None = None,
    location: Location = "place_of_performance",
    award_type: AwardType | None = None,
    limit: int = 20,
) -> ReproductionCode:
    request, year = resolve_rank(
        by, fiscal_year, agency, state, country, location, award_type, limit
    )
    name, code, amount = (
        ("name", "code", "amount")
        if by == "agency"
        else ("display_name", "shape_code", "aggregated_amount")
    )
    python = f"""
rows = json.loads(raw)["results"]
data = (
    pl.DataFrame(
        [
            {{
                "name": row["{name}"],
                "code": row["{code}"],
                "amount": float(row["{amount}"]),
            }}
            for row in rows
            if row["{code}"]
        ]
    )
    .sort(["amount", "code"], descending=[True, False])
    .head({limit})
)
"""
    r = f"""
data <- fromJSON("data/raw/usaspending.json")$results |>
  as_tibble() |>
  select(name = {name}, code = {code}, amount = {amount}) |>
  filter(!is.na(code), code != "") |>
  arrange(desc(amount), code) |>
  head({limit})
"""
    return _code(
        "usaspending_rank_awards",
        f"U.S. federal awards by {by}, fiscal year {year}",
        request,
        python,
        r,
        rank_warnings(by, year, agency, state, country, location, award_type),
    )
