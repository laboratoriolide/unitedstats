"""Python and R scripts for the IRS tools.

States and items are turned into codes from fixed lists and years are numbers, so
nothing a caller types can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput
from unitedstats.irs import constants, files, income, migration
from unitedstats.irs.constants import CLASSES, FIPS_TO_POSTAL, ITEMS, STATES, ItemName
from unitedstats.irs.schemas import IncomeRank, MigrationRank
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

PYTHON_FETCH = """\
{header}
# 0. Setup ----

import csv
import urllib.request
from pathlib import Path

import polars as pl

{settings}
# 1. Fetch, keeping the files as published ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def fetch(url):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        content = response.read()
    (raw_dir / url.rsplit("/", 1)[1]).write_bytes(content)
    rows = csv.reader(content.decode("utf-8-sig").splitlines())
    # The case of the headings changes from year to year.
    heading = [name.strip().upper() for name in next(rows)]
    return [dict(zip(heading, row)) for row in rows]


# 2. Prepare ----
"""

R_FETCH = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)

{settings}
# 1. Fetch, keeping the files as published ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
fetch <- function(url) {{
  path <- file.path("data/raw", basename(url))
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  rows <- read.csv(path, colClasses = "character", fileEncoding = "UTF-8-BOM")
  # The case of the headings changes from year to year.
  rename_with(rows, toupper)
}}

# 2. Prepare ----
"""

INCOME_PYTHON = """

def number(text):
    return int(text.replace(",", ""))


records = []
for year, url in URLS.items():
    rows = {{(row["STATE"].strip(), int(row["AGI_STUB"])): row for row in fetch(url)}}
    for item, (returns_column, amount_column) in ITEMS.items():
        for state in STATES:
            for code, income_class in CLASSES.items():
                row = rows.get((state, code))
                if row is None or amount_column not in row:
                    continue  # not published that year
                returns = number(row[returns_column])
                amount = number(row[amount_column])
                agi = number(row["A00100"])
                records.append(
                    {{
                        "state": state,
                        "year": year,
                        "income_class": income_class,
                        "all_returns": number(row["N1"]),
                        "individuals": number(row["N2"]),
                        "item": item,
                        "returns_with_item": returns,
                        "amount": amount,
                        "average": 1000 * amount / returns if returns else None,
                        "percent_of_agi": 100 * amount / agi if agi > 0 else None,
                    }}
                )

# Amounts are in thousands of current dollars, averages in dollars.
data = pl.DataFrame(records, infer_schema_length=None)
{finish}print(data)
"""

INCOME_R = """
number <- function(text) as.numeric(gsub(",", "", text))

read_year <- function(year) {{
  rows <- fetch(urls[[as.character(year)]]) |>
    mutate(STATE = trimws(STATE), AGI_STUB = as.integer(AGI_STUB)) |>
    filter(STATE %in% states, AGI_STUB %in% class_codes) |>
    arrange(match(STATE, states), AGI_STUB)
  bind_rows(lapply(names(items), function(item) {{
    columns <- items[[item]]
    if (!columns[2] %in% names(rows)) return(NULL) # not published that year
    returns <- number(rows[[columns[1]]])
    amount <- number(rows[[columns[2]]])
    agi <- number(rows$A00100)
    tibble(
      state = rows$STATE,
      year = year,
      income_class = class_names[match(rows$AGI_STUB, class_codes)],
      all_returns = number(rows$N1),
      individuals = number(rows$N2),
      item = item,
      returns_with_item = returns,
      amount = amount,
      average = if_else(returns > 0, 1000 * amount / returns, NA_real_),
      percent_of_agi = if_else(agi > 0, 100 * amount / agi, NA_real_)
    )
  }}))
}}

# Amounts are in thousands of current dollars, averages in dollars.
data <- bind_rows(lapply(years, read_year))
{finish}print(data)
"""

MIGRATION_PYTHON = """

def read_flows(url):
    \"\"\"(state, the other state or a group) -> returns, people, AGI.\"\"\"
    flows = {{}}
    for row in fetch(url):
        # The state the file is about comes first, then the other one.
        about, other, _, label = list(row.values())[:4]
        other = other.zfill(2)
        # Two different totals share code 97. Only the label tells them apart.
        if other == "97":
            same = "same state" in label.lower()
            other = "same state" if same else "other states"
        # -1 marks a flow that the IRS withholds.
        if row["N1"] != "-1":
            flows[about.zfill(2), other] = [int(row[c]) for c in ("N1", "N2", "AGI")]
    return flows


def flow(name, values):
    values = values or [None] * 3
    return {{f"{{name}}_{{m}}": v for m, v in zip(("returns", "people", "agi"), values)}}


def net(arrived, left):
    return [a - b for a, b in zip(arrived, left)] if arrived and left else None


records = []
for year, (inflow_url, outflow_url) in URLS.items():
    inflow, outflow = read_flows(inflow_url), read_flows(outflow_url)
    period = f"{{year - 1}}-{{year}}"
{loop}
# Income (agi) is in thousands of current dollars.
data = pl.DataFrame(records, infer_schema_length=None)
{finish}print(data)
"""

STATES_LOOP_PYTHON = """\
    for code, state in STATES.items():
        arrived = inflow[code, "other states"]
        left = outflow[code, "other states"]
        records.append(
            {"state": state, "period": period}
            | flow("arrived", arrived)
            | flow("left", left)
            | flow("net", net(arrived, left))
            | flow("arrived_from_abroad", inflow.get((code, "98")))
            | flow("left_abroad", outflow.get((code, "98")))
            | flow("moved_within_state", inflow.get((code, "same state")))
            | flow("stayed", inflow[code, code])
        )
"""
FLOWS_LOOP_PYTHON = """\
    for code, state in STATES.items():
        arrived = inflow.get((STATE, code))
        left = outflow.get((STATE, code))
        records.append(
            {"other_state": state, "period": period}
            | flow("arrived", arrived)
            | flow("left", left)
            | flow("net", net(arrived, left))
        )
"""

MIGRATION_R = """
# One row per state and other state or group, with returns, people and AGI.
read_flows <- function(url) {{
  rows <- fetch(url)
  # The state the file is about comes first, then the other one.
  tibble(
    about = sprintf("%02d", as.integer(rows[[1]])),
    other = sprintf("%02d", as.integer(rows[[2]])),
    label = tolower(rows[[4]]),
    returns = as.numeric(rows$N1),
    people = as.numeric(rows$N2),
    agi = as.numeric(rows$AGI)
  ) |>
    # Two different totals share code 97. Only the label tells them apart.
    mutate(other = case_when(
      other != "97" ~ other,
      grepl("same state", label, fixed = TRUE) ~ "same state",
      TRUE ~ "other states"
    )) |>
    # -1 marks a flow that the IRS withholds.
    filter(returns != -1)
}}

# The flows of some pairs, in order, as columns that start with `name`.
flow <- function(flows, about, other, name) {{
  found <- match(paste(about, other), paste(flows$about, flows$other))
  picked <- flows[found, c("returns", "people", "agi")]
  setNames(picked, paste0(name, "_", names(picked)))
}}

net <- function(arrived, left) {{
  setNames(arrived - left, c("net_returns", "net_people", "net_agi"))
}}

read_year <- function(year) {{
  inflow <- read_flows(inflow_urls[[as.character(year)]])
  outflow <- read_flows(outflow_urls[[as.character(year)]])
{loop}
}}

# Income (agi) is in thousands of current dollars.
data <- bind_rows(lapply(years, read_year))
{finish}print(data)
"""

STATES_LOOP_R = """\
  arrived <- flow(inflow, codes, "other states", "arrived")
  left <- flow(outflow, codes, "other states", "left")
  bind_cols(
    tibble(state = states, period = paste0(year - 1, "-", year)),
    arrived,
    left,
    net(arrived, left),
    flow(inflow, codes, "98", "arrived_from_abroad"),
    flow(outflow, codes, "98", "left_abroad"),
    flow(inflow, codes, "same state", "moved_within_state"),
    flow(inflow, codes, codes, "stayed")
  )"""
FLOWS_LOOP_R = """\
  arrived <- flow(inflow, state, codes, "arrived")
  left <- flow(outflow, state, codes, "left")
  bind_cols(
    tibble(other_state = states, period = paste0(year - 1, "-", year)),
    arrived,
    left,
    net(arrived, left)
  )"""

# Our ranking -> column of the scripts.
RANK_COLUMNS: dict[MigrationRank, str] = {
    "net_people": "net_people",
    "net_returns": "net_returns",
    "net_agi": "net_agi",
    "people_in": "arrived_people",
    "people_out": "left_people",
}


def _header(what: str, tool: str, page: str) -> str:
    return (
        f"# {what}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: Internal Revenue Service, Statistics of Income (no key)\n"
        f"# {page}\n"
        "# Output: `data`, and the published files in data/raw/\n"
    )


def _python_dict(name: str, pairs: dict[str, str]) -> str:
    """Values and keys come ready to print."""
    lines = "".join(f"    {key}: {value},\n" for key, value in pairs.items())
    return f"{name} = {{\n{lines}}}\n"


def _r_list(name: str, pairs: dict[str, str], kind: str = "c") -> str:
    lines = ",\n".join(f"  {key} = {value}" for key, value in pairs.items())
    return f"{name} <- {kind}(\n{lines}\n)\n"


def _r_strings(values: list[str]) -> str:
    return f"c({', '.join(map(json.dumps, values))})"


def _finish(column: str | None, label: str, top: int, lowest: bool) -> tuple[str, str]:
    """The lines that rank the rows and keep the first ones, in Python and R."""
    if column is None:
        return "", ""
    python = (
        f'data = data.drop_nulls("{column}").sort(\n'
        f'    ["{column}", "{label}"], descending=[{not lowest}, False]\n'
        f").head({top})\n"
    )
    order = column if lowest else f"desc({column})"
    r = (
        f"data <- data |>\n  filter(!is.na({column})) |>\n"
        f"  arrange({order}, {label}) |>\n  slice_head(n = {top})\n"
    )
    return python, r


def _code(
    tool: str, url: str, python: str, r: str, note: str, warnings: list[str]
) -> ReproductionCode:
    return ReproductionCode(
        tool=tool,
        source_url=url,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2"]),
        ],
        notes=[
            "Units: amounts in thousands of current dollars, averages in dollars.",
            note,
            *warnings,
        ],
    )


def _years(years: list[int] | None, first: int) -> list[int]:
    if not years:
        raise InvalidInput(
            "Give `years`, as in the result, so the script always reads the same files."
        )
    return files.check_years(years, first, datetime.now(UTC).year, "This data")


@validate_call(config=STRICT)
def income_scripts(
    states: list[str] | None = None,
    years: list[int] | None = None,
    items: list[ItemName] | None = None,
    by_income_class: bool = False,
    rank_by: IncomeRank | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> ReproductionCode:
    codes, items = income.check(
        states or ["US"], items or ["agi", "income_tax"], rank_by
    )
    top = rows_to_keep(rank_by, top, lowest, IncomeRank)
    asked = _years(years, constants.INCOME_FIRST_YEAR)
    income.check_ranking(rank_by, asked, by_income_class)
    classes = {
        code: name
        for code, name in CLASSES.items()
        if (code != constants.ALL_CLASSES) == by_income_class
    }
    urls = {year: json.dumps(constants.income_url(year)) for year in asked}
    header = _header(
        "Income and tax on individual tax returns, by state",
        "irs_get_state_income",
        constants.INCOME_PAGE,
    )
    finish = _finish(rank_by, "state", top, lowest)
    python = PYTHON_FETCH.format(
        header=header,
        settings=_python_dict("URLS", {str(y): url for y, url in urls.items()})
        + f"STATES = {json.dumps(codes)}\n"
        + "# Item -> columns with the number of returns and the amount.\n"
        + _python_dict(
            "ITEMS",
            {f'"{i}"': f'("{ITEMS[i].returns}", "{ITEMS[i].amount}")' for i in items},
        )
        + "# Size of adjusted gross income, as the file numbers it.\n"
        + _python_dict(
            "CLASSES", {str(code): json.dumps(name) for code, name in classes.items()}
        ),
    ) + INCOME_PYTHON.format(finish=finish[0])
    r = R_FETCH.format(
        header=header,
        settings=_r_list("urls", {f'"{y}"': url for y, url in urls.items()})
        + f"years <- c({', '.join(f'{year}L' for year in asked)})\n"
        + f"states <- {_r_strings(codes)}\n"
        + "# Item = columns with the number of returns and the amount.\n"
        + _r_list(
            "items",
            {i: f'c("{ITEMS[i].returns}", "{ITEMS[i].amount}")' for i in items},
            "list",
        )
        + "# Size of adjusted gross income, as the file numbers it.\n"
        + f"class_codes <- c({', '.join(f'{code}L' for code in classes)})\n"
        + f"class_names <- {_r_strings(list(classes.values()))}\n",
    ) + INCOME_R.format(finish=finish[1])
    return _code(
        "irs_get_state_income",
        constants.income_url(asked[0]),
        python,
        r,
        income.NOTE,
        [
            *([income.CLASS_WARNING] if by_income_class else []),
            *constants.item_warnings(items, asked),
        ],
    )


def _migration(
    tool: str,
    state: str | None,
    codes: list[str],
    years: list[int],
    finish: tuple[str, str],
) -> ReproductionCode:
    fips = {postal: code for code, postal in FIPS_TO_POSTAL.items()}
    pairs = {
        year: [json.dumps(constants.migration_url(year, i)) for i in (True, False)]
        for year in years
    }
    header = _header(
        "Moves between states, from tax returns", tool, constants.MIGRATION_PAGE
    )
    python = PYTHON_FETCH.format(
        header=header,
        settings="# Year of the second return -> files of arrivals and departures.\n"
        + _python_dict(
            "URLS",
            {
                str(year): f"(\n        {into},\n        {out},\n    )"
                for year, (into, out) in pairs.items()
            },
        )
        + (f'STATE = "{fips[state]}"  # {STATES[state]}\n' if state else "")
        + _python_dict("STATES", {f'"{fips[code]}"': f'"{code}"' for code in codes}),
    ) + MIGRATION_PYTHON.format(
        loop=FLOWS_LOOP_PYTHON if state else STATES_LOOP_PYTHON, finish=finish[0]
    )
    r = R_FETCH.format(
        header=header,
        settings="# By year of the second return.\n"
        + _r_list("inflow_urls", {f'"{y}"': into for y, (into, _) in pairs.items()})
        + _r_list("outflow_urls", {f'"{y}"': out for y, (_, out) in pairs.items()})
        + f"years <- c({', '.join(f'{year}L' for year in years)})\n"
        + (f'state <- "{fips[state]}" # {STATES[state]}\n' if state else "")
        + f"states <- {_r_strings(codes)}\n"
        + f"codes <- {_r_strings([fips[code] for code in codes])}\n",
    ) + MIGRATION_R.format(
        loop=FLOWS_LOOP_R if state else STATES_LOOP_R, finish=finish[1]
    )
    return _code(
        tool,
        constants.migration_url(years[0], True),
        python,
        r,
        migration.NOTE,
        migration.year_warnings(years),
    )


@validate_call(config=STRICT)
def state_migration_scripts(
    states: list[str] | None = None,
    years: list[int] | None = None,
    rank_by: MigrationRank | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> ReproductionCode:
    codes, _ = files.read_states(states or ["all states"], STATES)
    top = rows_to_keep(rank_by, top, lowest, MigrationRank)
    asked = _years(years, constants.MIGRATION_FIRST_YEAR)
    if rank_by:
        migration.check_one_year(asked, migration.RANK_ONE_YEAR)
    column = RANK_COLUMNS[rank_by] if rank_by else None
    return _migration(
        "irs_get_state_migration",
        None,
        codes,
        asked,
        _finish(column, "state", top, lowest),
    )


@validate_call(config=STRICT)
def flows_scripts(
    state: str,
    other_states: list[str] | None = None,
    years: list[int] | None = None,
    rank_by: MigrationRank = "people_in",
    top: int = 10,
    lowest: bool = False,
) -> ReproductionCode:
    code, others = migration.read_flows(state, other_states, top)
    asked = _years(years, constants.MIGRATION_FIRST_YEAR)
    if not other_states:
        migration.check_one_year(asked, migration.FLOWS_ONE_YEAR)
    column = None if other_states else RANK_COLUMNS[rank_by]
    return _migration(
        "irs_get_migration_flows",
        code,
        others,
        asked,
        _finish(column, "other_state", top, lowest),
    )
