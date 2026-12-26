"""Python and R scripts for the air quality tools.

Each reads EPA's list of files to find the newest full year, then the same yearly files.
Places are read by the tool's own rules, so nothing a caller types becomes code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.epa import constants
from unitedstats.epa.air import ENOUGH_DAYS, MEANING, NOT_EPA, Measure, Order
from unitedstats.epa.constants import FOLDER, IN_FILE, LICENCE, PAGE, STATES, Level
from unitedstats.epa.places import read_place, state_named
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON_START = """\
# {about}
# Written by UnitedStats ({tool}) on {today}
# Source: U.S. Environmental Protection Agency, AirData (no key)
# Output: `data`, and the raw files in data/raw/

# 0. Setup ----

import io
import re
import unicodedata
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

import polars as pl

FOLDER = "{folder}"
{settings}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def download(name):
    request = urllib.request.Request(
        f"{{FOLDER}}/{{name}}", headers={{"User-Agent": "unitedstats-script"}}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        (raw_dir / name).write_bytes(response.read())
    return raw_dir / name


def plain(name):
    \"\"\"'Saint Louis' -> 'st louis', and no accents.\"\"\"
    name = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    name = re.sub(r"[^a-z0-9]+", " ", name.replace("'", "")).strip()
    return re.sub(r"\\bsaint(e?)\\b", r"st\\1", name)


def read_year(file, year):
    name = f"annual_aqi_by_{{file}}_{{year}}"
    with zipfile.ZipFile(download(f"{{name}}.zip")) as archive:
        # The files write "Canon City" and "Mayaguez" wrong, with their accents.
        text = archive.read(f"{{name}}.csv").decode()
        text = text.replace("\\u00a4", "\\u00f1").replace("Mayagnez", "Mayag\\u00fcez")
    table = pl.read_csv(io.StringIO(text), infer_schema_length=None)
    if file == "county":
        table = table.with_columns(
            place=pl.col("County").str.strip_chars() + ", " + pl.col("State"),
            code=pl.lit(None, pl.String),
        )
    else:
        table = table.with_columns(place="CBSA", code=pl.col("CBSA Code").cast(pl.String))
    names, states = zip(*(place.rsplit(", ", 1) for place in table["place"]))
    over_100 = pl.sum_horizontal(
        "Unhealthy for Sensitive Groups Days",
        "Unhealthy Days",
        "Very Unhealthy Days",
        "Hazardous Days",
    )
    return table.select(
        "place",
        "code",
        year="Year",
        days_with_aqi="Days with AQI",
        good_days="Good Days",
        days_over_100=over_100,
        percent_good=(100 * pl.col("Good Days") / pl.col("Days with AQI")).round(1),
        median_aqi="Median AQI",
        max_aqi="Max AQI",
        name=pl.Series([plain(name) for name in names]),
        states=pl.Series([state.lower().split("-") for state in states]),
    )


# 1. Fetch ----

# Year -> the date of its file. States certify a year's data by May 1 of the next.
files = pl.read_csv(download("file_list.csv"))
dates = {{}}
for name, created in files.select("Filename", "Created").iter_rows():
    if found := re.fullmatch(rf"annual_aqi_by_{{FILES[0]}}_(\\d{{{{4}}}})\\.zip", name):
        dates[int(found[1])] = date.fromisoformat(created)
newest = max(year for year, day in dates.items() if day >= date(year + 1, 5, 1))
"""

R_START = """\
# {about}
# Written by UnitedStats ({tool}) on {today}
# Source: U.S. Environmental Protection Agency, AirData (no key)
# Output: `data`, and the raw files in data/raw/

# 0. Setup ----

library(dplyr)
library(httr2)

folder <- "{folder}"
{settings}

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

download <- function(name) {{
  path <- file.path("data/raw", name)
  request(paste0(folder, "/", name)) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  path
}}

# "Saint Louis" -> "st louis", and no accents.
plain <- function(name) {{
  name <- chartr("\\u00f1\\u00fc\\u00e1\\u00e9\\u00ed\\u00f3\\u00fa", "nuaeiou", tolower(name))
  name <- trimws(gsub("[^a-z0-9]+", " ", gsub("'", "", name)))
  gsub("\\\\bsaint(e?)\\\\b", "st\\\\1", name)
}}

read_year <- function(file, year) {{
  name <- paste0("annual_aqi_by_", file, "_", year)
  member <- unzip(download(paste0(name, ".zip")), exdir = tempdir())
  table <- read.csv(member, check.names = FALSE, encoding = "UTF-8")
  if (file == "county") {{
    place <- paste0(trimws(table$County), ", ", table$State)
    code <- NA_character_
  }} else {{
    place <- table$CBSA
    code <- as.character(table$`CBSA Code`)
  }}
  # The files write "Canon City" and "Mayaguez" wrong, with their accents.
  place <- gsub("\\u00a4", "\\u00f1", place)
  place <- gsub("Mayagnez", "Mayag\\u00fcez", place)
  tibble(
    place = place,
    code = code,
    year = table$Year,
    days_with_aqi = table$`Days with AQI`,
    good_days = table$`Good Days`,
    days_over_100 = table$`Unhealthy for Sensitive Groups Days` +
      table$`Unhealthy Days` + table$`Very Unhealthy Days` + table$`Hazardous Days`,
    percent_good = round(100 * good_days / days_with_aqi, 1),
    median_aqi = table$`Median AQI`,
    max_aqi = table$`Max AQI`,
    name = plain(sub(", [^,]*$", "", place)),
    states = strsplit(tolower(sub("^.*, ", "", place)), "-")
  )
}}

# 1. Fetch ----

# The date of each year's file. States certify a year's data by May 1 of the next.
list <- read.csv(download("file_list.csv"))
pattern <- paste0("^annual_aqi_by_", files[1], "_([0-9]{{4}})[.]zip$")
list <- list[grepl(pattern, list$Filename), ]
years <- as.integer(sub(pattern, "\\\\1", list$Filename))
newest <- max(years[as.Date(list$Created) >= as.Date(paste0(years + 1, "-05-01"))])
"""

PYTHON_GET = """\
last = END_YEAR or (max(dates) if START_YEAR else newest)
first = START_YEAR or last - YEARS + 1
years = [year for year in sorted(dates, reverse=True) if first <= year <= last]
tables = {
    file: pl.concat([read_year(file, year) for year in years]) for file in FILES
}

# 2. Prepare ----

rows = []
for file, key, state in PLACES:
    if key.isdigit():
        found = tables[file].filter(pl.col("code") == key)
    else:
        found = tables[file]
        if state:
            found = found.filter(pl.col("states").list.contains(state))
        if file == "county":
            found = found.filter(
                pl.col("name").str.replace_all(" ", "") == key.replace(" ", "")
            )
        else:
            # The city can be any in the metro area's name, but better the first.
            named = " " + pl.col("name") + " "
            found = found.filter(named.str.contains(f" {key} ", literal=True))
            first_city = found.filter(named.str.starts_with(f" {key} "))
            found = first_city if len(first_city) else found
    rows.append(found)
data = pl.concat(rows).drop("name", "states")
print(data)
"""

R_GET = """\
last <- end_year
if (is.null(last)) last <- if (is.null(start_year)) newest else max(years)
first <- if (is.null(start_year)) last - default_years + 1 else start_year
chosen <- sort(years[years >= first & years <= last], decreasing = TRUE)
tables <- lapply(files, function(f) bind_rows(lapply(chosen, read_year, file = f)))
names(tables) <- files

# 2. Prepare ----

find_place <- function(file, key, state) {
  table <- tables[[file]]
  if (grepl("^[0-9]+$", key)) return(filter(table, code == key))
  if (state != "") table <- table[sapply(table$states, function(s) state %in% s), ]
  if (file == "county") {
    return(filter(table, gsub(" ", "", name) == gsub(" ", "", key)))
  }
  # The city can be any in the metro area's name, but better the first.
  named <- paste0(" ", table$name, " ")
  is_first <- startsWith(named, paste0(" ", key, " "))
  if (any(is_first)) table[is_first, ] else {
    table[grepl(paste0(" ", key, " "), named, fixed = TRUE), ]
  }
}

data <- bind_rows(Map(find_place, place_files, place_keys, place_states)) |>
  select(-name, -states)
print(data)
"""

PYTHON_RANK = """\
data = read_year(FILES[0], YEAR or newest)

# 2. Prepare ----

if FILES[0] == "county":
    # Leave out monitors in Mexico and Canada, and movable ones.
    data = data.filter(
        pl.col("states").list.first().is_in(STATES), pl.col("name") != "mobile monitors"
    )
# Places with too few days of data cannot be compared.
data = data.filter(pl.col("days_with_aqi") >= ENOUGH_DAYS * pl.col("days_with_aqi").max())
if STATE:
    data = data.filter(pl.col("states").list.contains(STATE))
data = (
    data.with_columns(rank=pl.col(MEASURE).rank("min", descending=DESCENDING))
    .sort("rank", "place")
    .head(LIMIT)
    .drop("name", "states")
)
print(data)
"""

R_RANK = """\
data <- read_year(files[1], if (is.null(year)) newest else year)

# 2. Prepare ----

if (files[1] == "county") {
  # Leave out monitors in Mexico and Canada, and movable ones.
  data <- filter(data, sapply(states, first) %in% state_names, name != "mobile monitors")
}
# Places with too few days of data cannot be compared.
data <- filter(data, days_with_aqi >= enough_days * max(days_with_aqi))
if (!is.null(state)) data <- data[sapply(data$states, function(s) state %in% s), ]
data <- data |>
  mutate(rank = min_rank(if (descending) -.data[[measure]] else .data[[measure]])) |>
  arrange(rank, place) |>
  head(limit) |>
  select(-name, -states)
print(data)
"""


def _r(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, list):
        return "c(" + ", ".join(map(json.dumps, value)) + ")"
    return str(value).upper() if isinstance(value, bool) else json.dumps(value)


def _write(
    tool: str,
    about: str,
    python: tuple[dict[str, object], str],
    r: tuple[dict[str, object], str],
    notes: list[str],
) -> ReproductionCode:
    header = {
        "about": about,
        "tool": tool,
        "today": f"{datetime.now(UTC):%Y-%m-%d}",
        "folder": FOLDER,
    }
    python_code = PYTHON_START.format(
        **header, settings="\n".join(f"{k} = {v!r}" for k, v in python[0].items())
    )
    r_code = R_START.format(
        **header, settings="\n".join(f"{k} <- {_r(v)}" for k, v in r[0].items())
    )
    return ReproductionCode(
        tool=tool,
        source_url=PAGE,
        scripts=[
            Script(
                language="python", code=python_code + python[1], packages=["polars"]
            ),
            Script(language="r", code=r_code + r[1], packages=["dplyr", "httr2"]),
        ],
        notes=[
            LICENCE,
            "Units: days, and the air quality index, which goes from 0 to 500.",
            MEANING,
            "EPA replaces the files twice a year, so a later run can give revised figures.",
            *notes,
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def air_quality_scripts(
    places: list[str], start_year: int | None = None, end_year: int | None = None
) -> ReproductionCode:
    if not places:
        raise InvalidInput("Give at least one county or metro area.")
    if start_year and end_year and start_year > end_year:
        raise InvalidInput("start_year is after end_year.")
    asked = list(dict.fromkeys(read_place(place) for place in places))
    rows = []
    for wanted in asked:
        state = wanted.state or ""
        if wanted.level == "metro":
            state = STATES.get(state, "")
        rows.append((IN_FILE[wanted.level], wanted.key, state.lower()))
    files = list(dict.fromkeys(row[0] for row in rows))
    count = constants.DEFAULT_YEARS if len(asked) <= constants.FEW_PLACES else 1
    return _write(
        "epa_get_air_quality",
        "Air quality index of counties and metro areas, by year",
        (
            {
                "FILES": files,
                "PLACES": rows,
                "START_YEAR": start_year,
                "END_YEAR": end_year,
                "YEARS": count,
            },
            PYTHON_GET,
        ),
        (
            {
                "files": files,
                "place_files": [row[0] for row in rows],
                "place_keys": [row[1] for row in rows],
                "place_states": [row[2] for row in rows],
                "start_year": start_year,
                "end_year": end_year,
                "default_years": count,
            },
            R_GET,
        ),
        ["A name that fits several metro areas gives the rows of all of them."],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def ranking_scripts(
    level: Level = "metro",
    state: str | None = None,
    year: int | None = None,
    measure: Measure = "days_over_100",
    order: Order = "worst",
    limit: int = 10,
) -> ReproductionCode:
    if not 1 <= limit <= constants.MAX_RANKED:
        raise InvalidInput(f"limit must be from 1 to {constants.MAX_RANKED}.")
    within = state_named(state) if state else None
    if within:
        within = (within if level == "county" else STATES[within]).lower()
    names = [name.lower() for name in STATES]
    settings: dict[str, object] = {
        "files": [IN_FILE[level]],
        "state": within,
        "year": year,
        "measure": measure,
        "descending": (order == "worst") != (measure == "percent_good"),
        "limit": limit,
        "enough_days": ENOUGH_DAYS,
    }
    python = {k.upper(): v for k, v in settings.items()}
    if level == "county":
        python["STATES"] = names
        settings["state_names"] = names
    return _write(
        "epa_rank_air_quality",
        "Counties or metro areas by air quality in one year",
        (python, PYTHON_RANK),
        (settings, R_RANK),
        [NOT_EPA],
    )
