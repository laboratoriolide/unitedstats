"""Python and R scripts for census_get_population. See scripts.py for the rules."""

import json

from pydantic import validate_call

from unitedstats.census import constants, population
from unitedstats.census.schemas import RankBy
from unitedstats.census.scripts import AGENT, STRICT, r_pairs, r_strings, script_header
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
{header}
# 0. Setup ----

import csv
import urllib.request
from pathlib import Path

import polars as pl

URLS = {urls}
YEARS = {years}
NAMES = {names}
GEO_IDS = {geo_ids}
# Start of the GEO_ID, and state code or "".
GROUPS = {groups}

# 1. Fetch, keeping the raw files ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def fetch(url):
    request = urllib.request.Request(url, headers={{"User-Agent": "{agent}"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        content = response.read()
    (raw_dir / url.rsplit("/", 1)[1]).write_bytes(content)
    try:
        lines = content.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        lines = content.decode("latin-1").splitlines()
    # The state files write NPOPCHG_, and vintage 2021 wrote NATURALINC.
    for old, new in [("NPOPCHG_", "NPOPCHG"), ("NATURALINC", "NATURALCHG")]:
        lines[0] = lines[0].replace(old, new)
    return list(csv.DictReader(lines))


# 2. Prepare ----

# Parts of a place's code, by summary level.
CODES = {{
    "010": [],
    "020": ["REGION"],
    "030": ["DIVISION"],
    "040": ["STATE"],
    "050": ["STATE", "COUNTY"],
}}
COMPONENTS = {{
    "births": "BIRTHS",
    "deaths": "DEATHS",
    "natural_change": "NATURALCHG",
    "international_migration": "INTERNATIONALMIG",
    "domestic_migration": "DOMESTICMIG",
    "net_migration": "NETMIG",
    "residual": "RESIDUAL",
}}


def number(text):
    return None if text in ("", "X") else int(text)


records = []
for url in URLS:
    for row in fetch(url):
        level = row["SUMLEV"].zfill(3)
        county = level == "050"
        if county != ("/counties/" in url):
            continue  # the county file repeats the states
        geo_id = level + "0000US" + "".join(row[c] for c in CODES[level])
        name = f"{{row['CTYNAME']}}, {{row['STNAME']}}" if county else row["NAME"]
        in_group = any(
            geo_id.startswith(level + "0000US" + state) for level, state in GROUPS
        )
        named = name.lower() in NAMES or name.lower().removesuffix(" region") in NAMES
        if not (in_group or named or geo_id in GEO_IDS):
            continue
        for year in YEARS:
            people = number(row[f"POPESTIMATE{{year}}"])
            change = number(row[f"NPOPCHG{{year}}"])
            # The changes of 2020 cover April to June only.
            full = year > 2020 and people is not None and change is not None
            records.append(
                {{
                    "geo_id": geo_id,
                    "geography": name,
                    "year": year,
                    "population": people,
                    "change": change,
                    "percent_change": 100 * change / (people - change) if full else None,
                }}
                | {{k: number(row[f"{{c}}{{year}}"]) for k, c in COMPONENTS.items()}}
            )

# Population on July 1. Changes run from July 1 of the year before.
data = pl.DataFrame(records, infer_schema_length=None)
{finish}
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)

urls <- c({urls})
years <- c({years})
names_wanted <- c({names})
geo_ids <- c({geo_ids})
# Start of the GEO_ID, and state code or "".
groups <- list({groups})

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
options(HTTPUserAgent = "{agent}", timeout = 300)

# 1. Fetch, keeping the raw files ----

fetch <- function(url) {{
  raw <- file.path("data/raw", basename(url))
  download.file(url, raw, mode = "wb", quiet = TRUE)
  lines <- readLines(raw, warn = FALSE)
  if (all(validUTF8(lines))) {{
    Encoding(lines) <- "UTF-8"
  }} else {{
    lines <- iconv(lines, "latin1", "UTF-8")
  }}
  # The state files write NPOPCHG_, and vintage 2021 wrote NATURALINC.
  lines[1] <- sub("^\\ufeff", "", lines[1])
  lines[1] <- gsub("NPOPCHG_", "NPOPCHG", lines[1])
  lines[1] <- gsub("NATURALINC", "NATURALCHG", lines[1])
  read.csv(
    text = lines, colClasses = "character", check.names = FALSE, encoding = "UTF-8"
  )
}}

# 2. Prepare ----

number <- function(text) {{
  as.numeric(if_else(text %in% c("", "X"), NA_character_, text))
}}

read_places <- function(url) {{
  county_file <- grepl("/counties/", url, fixed = TRUE)
  rows <- fetch(url)
  level <- sprintf("%03d", as.integer(rows$SUMLEV))
  # The county file repeats the states.
  keep <- (level == "050") == county_file
  rows <- rows[keep, ]
  level <- level[keep]
  if (county_file) {{
    code <- paste0(rows$STATE, rows$COUNTY)
    geography <- paste0(rows$CTYNAME, ", ", rows$STNAME)
  }} else {{
    code <- case_when(
      level == "010" ~ "",
      level == "020" ~ rows$REGION,
      level == "030" ~ rows$DIVISION,
      TRUE ~ rows$STATE
    )
    geography <- rows$NAME
  }}
  geo_id <- paste0(level, "0000US", code)
  lower <- tolower(geography)
  chosen <- geo_id %in% geo_ids | lower %in% names_wanted |
    sub(" region$", "", lower) %in% names_wanted
  for (group in groups) {{
    chosen <- chosen | startsWith(geo_id, paste0(group[1], "0000US", group[2]))
  }}
  bind_rows(lapply(years, function(year) {{
    column <- function(name) number(rows[[paste0(name, year)]])
    tibble(
      geo_id = geo_id,
      geography = geography,
      year = year,
      population = column("POPESTIMATE"),
      change = column("NPOPCHG"),
      # The changes of 2020 cover April to June only.
      percent_change = if_else(year > 2020, 100 * change / (population - change), NA_real_),
      births = column("BIRTHS"),
      deaths = column("DEATHS"),
      natural_change = column("NATURALCHG"),
      international_migration = column("INTERNATIONALMIG"),
      domestic_migration = column("DOMESTICMIG"),
      net_migration = column("NETMIG"),
      residual = column("RESIDUAL")
    )[chosen, ]
  }}))
}}

# Population on July 1. Changes run from July 1 of the year before.
data <- bind_rows(lapply(urls, read_places)) |>
{finish}
print(data)
"""


@validate_call(config=STRICT)
def population_scripts(
    geographies: list[str] | None = None,
    years: list[int] | None = None,
    rank_by: RankBy | None = None,
    top: int | None = None,
    lowest: bool = False,
    min_population: int = 0,
    vintage: int | None = None,
) -> ReproductionCode:
    if not years or not vintage:
        raise InvalidInput(
            "Give `years` and `vintage`, as in the result, so the script always reads "
            "the same files."
        )
    if not (population.FIRST_VINTAGE <= vintage) or not all(
        population.FIRST_YEAR <= year <= vintage for year in years
    ):
        raise InvalidInput(f"Vintage {vintage} does not cover those years.")
    population.check_ranking(rank_by, years)
    top = rows_to_keep(rank_by, top, lowest, RankBy)
    selection, kinds = population.read_places(geographies or ["United States"])
    urls = [population.url(vintage, kind) for kind in sorted(kinds)]
    names = [name.lower() for name in selection.names]
    ordered = sorted(set(years), reverse=True)
    shared = {
        "header": script_header(
            f"Population estimates and components of change, Vintage {vintage}",
            "census_get_population",
            "Population Estimates Program",
        ),
        "agent": AGENT,
    }

    newest = ordered[0]
    python_steps, r_steps = [], []
    if min_population > 0:
        python_steps.append(
            f'large = data.filter(year={newest}).filter(pl.col("population") >= '
            f"{min_population})\n"
            'data = data.filter(pl.col("geo_id").is_in(large["geo_id"].to_list()))'
        )
        r_steps.append(
            f"  filter(geo_id %in% geo_id[year == {newest} & "
            f"population >= {min_population}]) |>\n"
        )
    if rank_by:
        python_steps.append(
            f'data = data.drop_nulls("{rank_by}").sort(\n'
            f'    ["{rank_by}", "geo_id"], descending=[{not lowest}, False]\n'
            f").head({top})"
        )
        order = rank_by if lowest else f"desc({rank_by})"
        r_steps.append(
            f"  filter(!is.na({rank_by})) |>\n"
            f"  arrange({order}, geo_id) |>\n"
            f"  head({top})"
        )
    else:
        python_steps.append(
            'data = data.sort(["geo_id", "year"], descending=[False, True])'
        )
        r_steps.append("  arrange(geo_id, desc(year))")

    python = PYTHON.format(
        **shared,
        urls=json.dumps(urls),
        years=ordered,
        names=json.dumps(names),
        geo_ids=json.dumps(selection.geo_ids),
        groups=json.dumps(selection.groups),
        finish="\n".join(python_steps),
    )
    r = R.format(
        **shared,
        urls=r_strings(urls),
        years=", ".join(f"{year}L" for year in ordered),
        names=r_strings(names),
        geo_ids=r_strings(selection.geo_ids),
        groups=r_pairs(selection.groups),
        finish="".join(r_steps),
    )
    return ReproductionCode(
        tool="census_get_population",
        source_url=constants.POPULATION_FILES,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr"]),
        ],
        notes=[
            "Units: people on July 1. Changes run from July 1 of the year before.",
            *population.static_warnings(ordered),
            population.PUERTO_RICO_WARNING,
            *([population.CONNECTICUT_WARNING] if True in kinds else []),
            *population.ranking_warnings(rank_by, kinds, min_population),
            "A later vintage revises every year since 2020.",
        ],
    )
