"""Python and R scripts for census_get_small_areas. See scripts.py for the rules."""

import json

from pydantic import validate_call

from unitedstats.census import constants, small_area
from unitedstats.census.schemas import SmallAreaMeasure
from unitedstats.census.scripts import AGENT, STRICT, r_pairs, r_strings, script_header
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
{header}
# 0. Setup ----

import urllib.request
from pathlib import Path

import polars as pl
import xlrd

BASE = "{base}"
YEARS = {years}
# Measure -> column of its estimate. Its 90 percent interval is in the next two.
MEASURES = {measures}
# Names without spaces, accents or periods, since the files write some in two ways.
NAMES = {names}
GEO_IDS = {geo_ids}
# Start of the GEO_ID, and state code or "".
GROUPS = {groups}

# 1. Fetch, keeping the raw files ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def fetch(year):
    name = f"est{{year % 100:02}}all.xls"
    url = f"{{BASE}}/{{year}}/{{year}}-state-and-county/{{name}}"
    request = urllib.request.Request(url, headers={{"User-Agent": "{agent}"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        content = response.read()
    (raw_dir / name).write_bytes(content)
    sheet = xlrd.open_workbook(file_contents=content).sheet_by_index(0)
    rows = [sheet.row_values(n) for n in range(sheet.nrows)]
    first = next(n for n, row in enumerate(rows) if row[3] == "United States")
    # Notes at the end have no postal code.
    return [row for row in rows[first:] if str(row[2]).strip()]


# 2. Prepare ----

records = []
for year in YEARS:
    state = ""
    for row in fetch(year):
        # A code is text in some rows and a number in others.
        fips, county = f"{{int(float(row[0])):02}}", f"{{int(float(row[1])):03}}"
        name = str(row[3]).strip()
        if fips == "00":
            geo_id = "0100000US"
        elif county == "000":
            geo_id, state = "0400000US" + fips, name
        else:
            geo_id, name = "0500000US" + fips + county, f"{{name}}, {{state}}"
        for measure, column in MEASURES.items():
            cells = row[column : column + 3]
            # A missing figure is a period or nothing.
            whole = all(isinstance(cell, float) for cell in cells)
            records.append(
                [geo_id, name, year, measure, *(cells if whole else [None] * 3)]
            )

columns = {{
    "geo_id": pl.String,
    "geography": pl.String,
    "year": pl.Int64,
    "measure": pl.String,
    "estimate": pl.Float64,
    "low": pl.Float64,
    "high": pl.Float64,
}}
data = pl.DataFrame(records, schema=columns, orient="row")
# A county can change its name and keep its code, so any year's name will do.
plain = pl.col("geography").str.to_lowercase().str.replace_all("[^a-z0-9,]", "")
named = data.filter(plain.is_in(NAMES))["geo_id"]
chosen = pl.col("geo_id").is_in([*GEO_IDS, *named.unique().to_list()])
for level, state in GROUPS:
    chosen = chosen | pl.col("geo_id").str.starts_with(f"{{level}}0000US{{state}}")
data = data.filter(chosen)
{finish}
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(readxl)

base <- "{base}"
years <- c({years})
# Measure -> column of its estimate. Its 90 percent interval is in the next two.
measures <- c({measures})
# Names without spaces, accents or periods, since the files write some in two ways.
names_wanted <- c({names})
geo_ids <- c({geo_ids})
# Start of the GEO_ID, and state code or "".
groups <- list({groups})

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
options(HTTPUserAgent = "{agent}", timeout = 300)

# 1. Fetch, keeping the raw files ----

fetch <- function(year) {{
  name <- sprintf("est%02dall.xls", year %% 100)
  raw <- file.path("data/raw", name)
  url <- sprintf("%s/%d/%d-state-and-county/%s", base, year, year, name)
  download.file(url, raw, mode = "wb", quiet = TRUE)
  rows <- as.data.frame(suppressMessages(
    read_excel(raw, sheet = 1, col_names = FALSE, col_types = "text")
  ))
  rows <- rows[which(rows[[4]] == "United States")[1]:nrow(rows), ]
  # Notes at the end have no postal code.
  rows[!is.na(rows[[3]]) & trimws(rows[[3]]) != "", ]
}}

# 2. Prepare ----

# A missing figure is a period or nothing.
number <- function(text) suppressWarnings(as.numeric(text))

read_year <- function(year) {{
  rows <- fetch(year)
  fips <- sprintf("%02d", as.integer(number(rows[[1]])))
  county <- sprintf("%03d", as.integer(number(rows[[2]])))
  name <- trimws(rows[[4]])
  is_county <- county != "000"
  state <- name[!is_county][match(fips, fips[!is_county])]
  geo_id <- case_when(
    fips == "00" ~ "0100000US",
    is_county ~ paste0("0500000US", fips, county),
    TRUE ~ paste0("0400000US", fips)
  )
  bind_rows(lapply(names(measures), function(measure) {{
    column <- measures[[measure]]
    tibble(
      geo_id = geo_id,
      geography = if_else(is_county, paste0(name, ", ", state), name),
      year = year,
      measure = measure,
      estimate = number(rows[[column]]),
      low = number(rows[[column + 1]]),
      high = number(rows[[column + 2]])
    )
  }}))
}}

data <- bind_rows(lapply(years, read_year))
# A county can change its name and keep its code, so any year's name will do.
plain <- gsub("[^a-z0-9,]", "", tolower(data$geography))
named <- data$geo_id[plain %in% names_wanted]
chosen <- data$geo_id %in% c(geo_ids, named)
for (group in groups) {{
  chosen <- chosen | startsWith(data$geo_id, paste0(group[1], "0000US", group[2]))
}}
data <- data[chosen, ] |>
{finish}
print(data)
"""


@validate_call(config=STRICT)
def small_area_scripts(
    geographies: list[str] | None = None,
    years: list[int] | None = None,
    measures: list[SmallAreaMeasure] | None = None,
    rank_by: SmallAreaMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> ReproductionCode:
    if not years:
        raise InvalidInput(
            "Give `years`, as in the result, so the script always reads the same files."
        )
    early = [year for year in years if year < small_area.FIRST_YEAR]
    if early:
        raise InvalidInput(small_area.too_early(early))
    selection = small_area.read_places(geographies or ["United States"])
    chosen = small_area.read_measures(measures or ([rank_by] if rank_by else None))
    small_area.check_ranking(rank_by, chosen, years)
    keep = rows_to_keep(rank_by, top, lowest, SmallAreaMeasure)
    ordered = sorted(set(years), reverse=True)
    columns = {name: small_area.MEASURES[name].column for name in chosen}
    names = [small_area.plain(name) for name in selection.names]
    shared = {
        "header": script_header(
            "Poverty and median household income of small areas",
            "census_get_small_areas",
            small_area.SOURCE,
        ),
        "agent": AGENT,
        "base": constants.SMALL_AREA_FILES,
    }
    if rank_by:
        python_finish = (
            f'first = data.filter(pl.col("measure") == "{rank_by}").drop_nulls("estimate")\n'
            "first = first.sort(\n"
            f'    ["estimate", "geo_id"], descending=[{not lowest}, False]\n'
            f').head({keep}).select("geo_id")\n'
            'data = first.join(data, on="geo_id", how="left", maintain_order="left")'
        )
        order = "estimate" if lowest else "desc(estimate)"
        r_finish = (
            f'  filter(measure == "{rank_by}", !is.na(estimate)) |>\n'
            f"  arrange({order}, geo_id) |>\n"
            f"  head({keep}) |>\n"
            "  select(geo_id) |>\n"
            '  left_join(data, by = "geo_id")'
        )
    else:
        python_finish = 'data = data.sort(["geo_id", "year"], descending=[False, True])'
        r_finish = "  arrange(geo_id, desc(year))"
    python = PYTHON.format(
        **shared,
        years=ordered,
        measures=json.dumps(columns),
        names=json.dumps(names),
        geo_ids=json.dumps(selection.geo_ids),
        groups=json.dumps(selection.groups),
        finish=python_finish,
    )
    r = R.format(
        **shared,
        years=", ".join(f"{year}L" for year in ordered),
        # R counts from 1.
        measures=", ".join(f"{name} = {n + 1}L" for name, n in columns.items()),
        names=r_strings(names),
        geo_ids=r_strings(selection.geo_ids),
        groups=r_pairs(selection.groups),
        finish=r_finish,
    )
    units = "; ".join(f"{m}: {small_area.MEASURES[m].units.lower()}" for m in chosen)
    return ReproductionCode(
        tool="census_get_small_areas",
        source_url=constants.SMALL_AREA_FILES,
        scripts=[
            Script(language="python", code=python, packages=["polars", "xlrd"]),
            Script(language="r", code=r, packages=["dplyr", "readxl"]),
        ],
        notes=[
            f"Units: {units}. low and high are a 90 percent confidence interval.",
            *small_area.static_warnings(ordered, chosen, selection, rank_by),
            f"{small_area.CONNECTICUT} Do not compare the two.",
        ],
    )
