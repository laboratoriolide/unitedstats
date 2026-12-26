"""Python and R scripts for the Census tools, which read the same public files.

Country and place names go into the code as JSON strings, whose escapes Python and R
both read, so nothing a caller types can become code.
"""

import json
from datetime import UTC, datetime
from typing import Literal

from pydantic import ConfigDict, validate_call

from unitedstats.archive.pins import Pins
from unitedstats.census import acs, constants
from unitedstats.census.schemas import Dataset
from unitedstats.census.trade import ALIASES, HEADLINE, WORLDS, units
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import ReproductionCode, Script

# Pins is a class of our own, so a caller cannot send one.
STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
AGENT = "unitedstats-script"
REVISIONS = "Census revises past months, so a later run can return different figures."

TRADE_PYTHON = """\
{header}
# 0. Setup ----

import re
import urllib.request
from pathlib import Path

import openpyxl
import polars as pl

URL = "{url}"
# Full names or Census codes, or "all countries".
PARTNERS = {partners}
START_YEAR = {start}
END_YEAR = {end}

# 1. Fetch, keeping the raw file ----

raw = Path("data/raw/census_trade_country.xlsx")
raw.parent.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(URL, headers={{"User-Agent": "{agent}"}})
with urllib.request.urlopen(request, timeout=120) as response:
    raw.write_bytes(response.read())

# 2. Prepare ----


def words(name):
    # "South Korea" matches "Korea, South".
    return set(re.findall("[a-z]+", name.lower())) - {{"the", "of", "and"}}


sheet = openpyxl.load_workbook(raw, read_only=True).worksheets[0]
heading, *rows = sheet.iter_rows(values_only=True)
rows = [dict(zip(heading, row)) for row in rows if row[0] is not None]


newest = {{}}  # code -> its last year
for row in rows:
    code = row["CTY_CODE"]
    newest[code] = max(newest.get(code, row), row, key=lambda r: int(r["year"]))


def codes(partner):
    if partner.lower() == "all countries":
        return [c for c in newest if c >= "1000"]  # lower codes are regions and groups
    if partner in newest:
        return [partner]
    same = [c for c, r in newest.items() if words(r["CTYNAME"]) == words(partner)]
    if not same:
        raise SystemExit(f"No partner is called {{partner!r}}. Use a full name or a code.")
    # Sudan and a few others have a second code for earlier borders.
    return [max(same, key=lambda c: int(newest[c]["year"]))]


wanted = {{code for partner in PARTNERS for code in codes(partner)}}

# Months not published yet are zeros. World trade (code 0015) is never zero, so its
# last month with trade is the last one published.
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
world = max((r for r in rows if r["CTY_CODE"] == "0015"), key=lambda r: int(r["year"]))
latest_year = int(world["year"])
latest_month = max(n for n, m in enumerate(MONTHS, start=1) if world["E" + m])
START_YEAR = START_YEAR or (END_YEAR or latest_year) - {span}
END_YEAR = END_YEAR or latest_year

records = []
for row in rows:
    year = int(row["year"])
    if row["CTY_CODE"] not in wanted or not START_YEAR <= year <= END_YEAR:
        continue
    last = latest_month if year == latest_year else 12
{python_loop}
for code in sorted(wanted - {{record["code"] for record in records}}):
    print("No data in these years for", newest[code]["CTYNAME"])
if not records:
    raise SystemExit("No data for these partners and years.")

# Millions of U.S. dollars, goods on a Census basis. Not seasonally adjusted, except
# code 0004.
data = pl.DataFrame(records, infer_schema_length=None).sort(
    ["code", "period"], descending=[False, True]
)
print(data)
"""

PYTHON_ANNUAL = """\
    records.append(
        {
            "code": row["CTY_CODE"],
            "partner": row["CTYNAME"],
            "period": str(year),
            "months": last,  # fewer than 12 means the year is incomplete
            "exports": float(row["EYR"]),
            "imports": float(row["IYR"]),
            "balance": float(row["EYR"] - row["IYR"]),
        }
    )
"""
PYTHON_MONTHLY = """\
    for number, month in enumerate(MONTHS[:last], start=1):
        records.append(
            {
                "code": row["CTY_CODE"],
                "partner": row["CTYNAME"],
                "period": f"{year}-{number:02d}",
                "exports": float(row["E" + month]),
                "imports": float(row["I" + month]),
                "balance": float(row["E" + month] - row["I" + month]),
            }
        )
"""

TRADE_R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(readxl)

url <- "{url}"
# Full names or Census codes, or "all countries".
partners <- c({partners})
start_year <- {start}
end_year <- {end}

# 1. Fetch, keeping the raw file ----

raw <- "data/raw/census_trade_country.xlsx"
dir.create(dirname(raw), recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("{agent}") |>
  req_perform(path = raw)

# 2. Prepare ----

# "South Korea" matches "Korea, South".
key <- function(names) {{
  vapply(tolower(names), function(name) {{
    words <- regmatches(name, gregexpr("[a-z]+", name))[[1]]
    paste(sort(unique(setdiff(words, c("the", "of", "and")))), collapse = " ")
  }}, character(1), USE.NAMES = FALSE)
}}

all_rows <- read_excel(raw, guess_max = 10000) |>
  mutate(year = as.integer(year), CTY_CODE = as.character(CTY_CODE))

# Months not published yet are zeros. World trade (code 0015) is never zero, so its
# last month with trade is the last one published.
world <- all_rows |>
  filter(CTY_CODE == "0015") |>
  slice_max(year, n = 1)
latest_year <- world$year
latest_month <- max(which(unlist(world[paste0("E", toupper(month.abb))]) != 0))
if (is.na(end_year)) end_year <- latest_year
if (is.na(start_year)) start_year <- end_year - {span}

newest <- slice_max(all_rows, year, n = 1, by = CTY_CODE)
codes <- function(partner) {{
  # Lower codes are regions and groups.
  if (tolower(partner) == "all countries") return(newest$CTY_CODE[newest$CTY_CODE >= "1000"])
  if (partner %in% newest$CTY_CODE) return(partner)
  same <- filter(newest, key(CTYNAME) == key(partner))
  if (nrow(same) == 0) {{
    stop("No partner is called '", partner, "'. Use a full name or a code.")
  }}
  # Sudan and a few others have a second code for earlier borders.
  slice_max(same, year, n = 1, with_ties = FALSE)$CTY_CODE
}}

wanted <- unique(unlist(lapply(partners, codes)))
rows <- filter(all_rows, CTY_CODE %in% wanted, year >= start_year, year <= end_year)
for (code in setdiff(wanted, rows$CTY_CODE)) {{
  message("No data in these years for ", newest$CTYNAME[newest$CTY_CODE == code])
}}
if (nrow(rows) == 0) stop("No data for these partners and years.")

# Millions of U.S. dollars, goods on a Census basis. Not seasonally adjusted, except
# code 0004.
{r_loop}
print(data)
"""

R_ANNUAL = """\
data <- rows |>
  transmute(
    code = CTY_CODE,
    partner = CTYNAME,
    period = as.character(year),
    # Fewer than 12 months means the year is incomplete.
    months = if_else(year == latest_year, latest_month, 12L),
    exports = EYR,
    imports = IYR,
    balance = EYR - IYR
  ) |>
  arrange(code, desc(period))"""
R_MONTHLY = """\
data <- bind_rows(lapply(1:12, function(number) {
  month <- toupper(month.abb[number])
  rows |>
    filter(year < latest_year | number <= latest_month) |>
    transmute(
      code = CTY_CODE,
      partner = CTYNAME,
      period = sprintf("%d-%02d", year, number),
      exports = .data[[paste0("E", month)]],
      imports = .data[[paste0("I", month)]],
      balance = exports - imports
    )
})) |>
  arrange(code, desc(period))"""

ACS_PYTHON = """\
{header}
# 0. Setup ----

import urllib.request
from pathlib import Path

import polars as pl

BASE = "{base}"
YEARS = {years}
# Table, and line within it. An empty line means the whole table.
VARIABLES = {variables}
NAMES = {names}
GEO_IDS = {geo_ids}
# Start of the GEO_ID, and state code or "".
GROUPS = {groups}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def fetch(url, level_column):
    \"\"\"The rows of a file, from the nation down to counties for 5-year files.\"\"\"
    request = urllib.request.Request(url, headers={{"User-Agent": "{agent}"}})
    lines = []
    with urllib.request.urlopen(request, timeout=120) as response:
        for line in response:
            level = line.split(b"|")[level_column][:3]
            if {n} == 5 and level.isdigit() and level > b"050":
                break  # the rest of a 5-year file is smaller places
            lines.append(line)
    (raw_dir / url.rsplit("/", 1)[1]).write_bytes(b"".join(lines))
    text = b"".join(lines).decode("utf-8-sig")
    return [line.split("|") for line in text.splitlines()]


def number(text):
    # Large negative numbers are codes for "no value", not values.
    return float(text) if text and float(text) > -200_000_000 else None


# 1. Fetch and prepare ----

records = []
for year in YEARS:
    folder = f"{{BASE}}/{{year}}/table-based-SF"
    heading, *rows = fetch(f"{{folder}}/documentation/Geos{{year}}{n}YR.txt", 2)
    places = {{}}
    for row in rows:
        place = dict(zip(heading, row))
        geo_id, name = place["GEO_ID"], place["NAME"]
        in_group = any(
            geo_id.startswith(level) and geo_id.partition("US")[2].startswith(state)
            for level, state in GROUPS
        )
        chosen = in_group or geo_id in GEO_IDS or name.lower() in NAMES
        if chosen and place["COMPONENT"] == "00":
            places[geo_id] = name
    for table, line in VARIABLES:
        url = f"{{folder}}/data/{n}YRData/acsdt{n}y{{year}}-{{table.lower()}}.dat"
        heading, *rows = fetch(url, 0)
        for row in rows:
            if row[0] not in places:
                continue
            cells = dict(zip(heading, row))
            for column in heading:
                if not column.startswith(f"{{table}}_E{{line}}"):
                    continue
                margin = cells[column.replace("_E", "_M")]
                # This code marks a median beyond the end of the published scale.
                open_ended = margin == "-333333333"
                records.append(
                    {{
                        "variable": column.replace("_E", "_"),
                        "geo_id": row[0],
                        "geography": places[row[0]],
                        "year": year,
                        "estimate": None if open_ended else number(cells[column]),
                        "margin_of_error": {python_margin},
                    }}
                )

# Margins of error are at the 90 percent confidence level.
data = pl.DataFrame(records, infer_schema_length=None).sort(
    ["variable", "geo_id", "year"], descending=[False, False, True]
)
print(data)
"""

ACS_R = """\
{header}
# 0. Setup ----

library(dplyr)

base <- "{base}"
years <- c({years})
# Table, and line within it. An empty line means the whole table.
variables <- list({variables})
names_wanted <- c({names})
geo_ids <- c({geo_ids})
# Start of the GEO_ID, and state code or "".
groups <- list({groups})

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
options(HTTPUserAgent = "{agent}", timeout = 300)

# The rows of a file. 5-year files list the nation down to counties first, so they are
# read in blocks until the first smaller place.
fetch <- function(url, level_column) {{
  connection <- url(url, open = "r", encoding = "UTF-8")
  on.exit(close(connection))
  lines <- character()
  repeat {{
    block <- readLines(connection, n = {r_lines}, warn = FALSE)
    lines <- c(lines, block)
    last <- strsplit(tail(lines, 1), "|", fixed = TRUE)[[1]][level_column]
    if (length(block) == 0 || ({n} == 5 && substr(last, 1, 3) > "050")) break
  }}
  writeLines(lines, file.path("data/raw", basename(url)))
  read.table(
    text = lines, sep = "|", header = TRUE, quote = "", comment.char = "",
    colClasses = "character", check.names = FALSE, encoding = "UTF-8"
  )
}}

# Large negative numbers are codes for "no value", not values.
number <- function(text) {{
  value <- as.numeric(text)
  if_else(value > -200000000, value, NA_real_)
}}

in_groups <- function(geo_id) {{
  chosen <- rep(FALSE, length(geo_id))
  for (group in groups) {{
    chosen <- chosen | (
      startsWith(geo_id, group[1]) & startsWith(sub("^.*?US", "", geo_id), group[2])
    )
  }}
  chosen
}}

# 1. Fetch and prepare ----

read_year <- function(year) {{
  folder <- sprintf("%s/%d/table-based-SF", base, year)
  places <- fetch(sprintf("%s/documentation/Geos%d{n}YR.txt", folder, year), 3) |>
    filter(
      COMPONENT == "00",
      GEO_ID %in% geo_ids | tolower(NAME) %in% names_wanted | in_groups(GEO_ID)
    )
  bind_rows(lapply(variables, function(variable) {{
    file <- sprintf("acsdt{n}y%d-%s.dat", year, tolower(variable[1]))
    rows <- fetch(sprintf("%s/data/{n}YRData/%s", folder, file), 1) |>
      filter(GEO_ID %in% places$GEO_ID)
    columns <- names(rows)[startsWith(names(rows), paste0(variable[1], "_E", variable[2]))]
    bind_rows(lapply(columns, function(column) {{
      margin <- rows[[sub("_E", "_M", column)]]
      tibble(
        variable = sub("_E", "_", column),
        geo_id = rows$GEO_ID,
        geography = places$NAME[match(rows$GEO_ID, places$GEO_ID)],
        year = year,
        # This code marks a median beyond the end of the published scale.
        estimate = if_else(margin == "-333333333", NA_real_, number(rows[[column]])),
        margin_of_error = {r_margin}
      )
    }}))
  }}))
}}

# Margins of error are at the 90 percent confidence level.
data <- bind_rows(lapply(years, read_year)) |>
  arrange(variable, geo_id, desc(year))
print(data)
"""


def script_header(what: str, tool: str, source: str) -> str:
    return (
        f"# {what}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: U.S. Census Bureau, {source} (no key)\n"
        "# Output: `data`, and the raw files in data/raw/\n"
    )


def r_strings(values: list[str]) -> str:
    return ", ".join(json.dumps(v) for v in values)


def r_pairs(pairs: list[tuple[str, str]]) -> str:
    return ", ".join(f"c({r_strings(list(pair))})" for pair in pairs)


@validate_call(config=STRICT)
def trade_scripts(
    partners: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
    frequency: Literal["annual", "monthly"] = "annual",
    pins: Pins | None = None,
) -> ReproductionCode:
    names = [ALIASES.get(p.strip().lower(), p.strip()) for p in partners]
    if not all(names) or not names:
        raise InvalidInput("Name at least one trading partner.")
    monthly = frequency == "monthly"
    url = (
        pins.url("census-trade-country", "this trade") if pins else constants.TRADE_FILE
    )
    shared = {
        "header": script_header(
            f"U.S. trade in goods by partner, {frequency}",
            "census_get_trade",
            "U.S. Trade in Goods by Country",
        ),
        "url": url,
        "agent": AGENT,
        "span": 1 if monthly else 4,
    }
    python = TRADE_PYTHON.format(
        **shared,
        partners=json.dumps(names),
        start=start_year,
        end=end_year,
        python_loop=PYTHON_MONTHLY if monthly else PYTHON_ANNUAL,
    )
    r = TRADE_R.format(
        **shared,
        partners=r_strings(names),
        start=start_year or "NA",
        end=end_year or "NA",
        r_loop=R_MONTHLY if monthly else R_ANNUAL,
    )
    result = ReproductionCode(
        tool="census_get_trade",
        source_url=url,
        scripts=[
            Script(language="python", code=python, packages=["openpyxl", "polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2", "readxl"]),
        ],
        notes=[
            f"Units: {units(WORLDS)}.",
            HEADLINE,
            *([] if pins else [REVISIONS]),
            "The scripts match a full country name or a code, not part of a name.",
        ],
    )
    return pins.fix(result) if pins else result


# This code marks an estimate matched to an independent one. Census: treat it as zero.
CONTROLLED_PYTHON = '0.0 if margin == "-555555555" else number(margin)'
CONTROLLED_R = 'if_else(margin == "-555555555", 0, number(margin))'


def _in_connecticut(selection: acs.Selection) -> bool:
    """Whether the places can include counties of Connecticut."""
    areas = ("county, connecticut", "planning region, connecticut")
    return (
        any(place.startswith("0500000US09") for place in selection.geo_ids)
        or any(name.lower().endswith(areas) for name in selection.names)
        or any(
            level == "050" and state in ("", "09") for level, state in selection.groups
        )
    )


@validate_call(config=STRICT)
def acs_scripts(
    variables: list[str],
    geographies: list[str] | None = None,
    years: list[int] | None = None,
    dataset: Dataset = "1-year",
) -> ReproductionCode:
    return acs_code(variables, geographies, years, dataset)


def acs_code(
    variables: list[str],
    geographies: list[str] | None,
    years: list[int] | None,
    dataset: Dataset,
    controlled_as_zero: bool = False,
) -> ReproductionCode:
    """`controlled_as_zero`: the margin of an estimate without sampling error is 0."""
    if not years:
        raise InvalidInput(
            "Give `years`, as in the result, so the script always reads the same files."
        )
    pairs = [(t, line or "") for t, line in acs.read_variables(variables)]
    selection = acs.read_geographies(geographies or ["United States"])
    names = [name.lower() for name in selection.names]
    shared = {
        "header": script_header(
            f"American Community Survey, {dataset} estimates",
            "census_get_acs",
            "ACS table-based summary file",
        ),
        "base": constants.ACS_FILES,
        "agent": AGENT,
        "n": dataset[0],
    }
    ordered = sorted(set(years))
    python = ACS_PYTHON.format(
        **shared,
        years=ordered,
        variables=json.dumps(pairs),
        names=json.dumps(names),
        geo_ids=json.dumps(selection.geo_ids),
        groups=json.dumps(selection.groups),
        python_margin=CONTROLLED_PYTHON if controlled_as_zero else "number(margin)",
    )
    r = ACS_R.format(
        **shared,
        years=", ".join(f"{y}L" for y in ordered),
        variables=r_pairs(pairs),
        names=r_strings(names),
        geo_ids=r_strings(selection.geo_ids),
        groups=r_pairs(selection.groups),
        r_lines=1000 if dataset == "5-year" else -1,
        r_margin=CONTROLLED_R if controlled_as_zero else "number(margin)",
    )
    return ReproductionCode(
        tool="census_get_acs",
        source_url=constants.ACS_FILES,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr"]),
        ],
        notes=[
            (
                "Units: those of each variable, which census_search_acs gives. Dollars "
                "are those of each year, not adjusted for inflation."
            ),
            "Margins of error are at the 90 percent confidence level.",
            *acs.comparisons(ordered[::-1], [], dataset),
            *acs.connecticut(ordered, _in_connecticut(selection)),
            (
                "A missing margin of error is empty in the script. The tool's `note` "
                "says why it is missing."
            ),
            "`year` is the last year of a 5-year period.",
        ],
    )
