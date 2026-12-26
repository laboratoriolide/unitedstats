"""Python and R scripts for census_get_indicators.

Indicator names are checked against a fixed set of characters, none of which can end a
string, so nothing a caller types can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.archive.pins import Pins
from unitedstats.census.indicators import (
    LICENCE,
    PROGRAMS,
    UNITS,
    URL,
    newest_warning,
    read_names,
    read_years,
    survey_warnings,
)
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
{header}
# 0. Setup ----

import csv
import urllib.request
{python_zipfile}from pathlib import Path

import polars as pl

{python_url}
# Program, category, data type, place, and SA or NSA (seasonally adjusted or not).
INDICATORS = {names}
START_YEAR = {start}
END_YEAR = {end}

# 1. Fetch, keeping each raw file ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def section(lines, name):
    # A section ends at a blank line.
    first = lines.index(name) + 1
    last = lines.index("", first) if "" in lines[first:] else len(lines)
    return list(csv.DictReader(lines[first:last]))


rows = []
for program in sorted({{name.split("/")[0] for name in INDICATORS}}):
    path = raw_dir / f"census_{{program}}.{kind}"
    request = urllib.request.Request(
        {python_address}, headers={{"User-Agent": "unitedstats-script"}}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        path.write_bytes(response.read())
{python_text}    lines = [line.rstrip() for line in text.splitlines()]
    categories = {{r["cat_idx"]: r for r in section(lines, "CATEGORIES")}}
    types = {{r["dt_idx"]: r for r in section(lines, "DATA TYPES")}}
    places = {{r["geo_idx"]: r for r in section(lines, "GEO LEVELS")}}
    periods = {{r["per_idx"]: r["per_name"] for r in section(lines, "TIME PERIODS")}}
    for row in section(lines, "DATA"):
        # Rows with an error type hold sampling errors, not estimates.
        if row["et_idx"] != "0":
            continue
        category, kind = categories[row["cat_idx"]], types[row["dt_idx"]]
        name = "/".join(
            [
                program,
                category["cat_code"],
                kind["dt_code"],
                places[row["geo_idx"]]["geo_code"],
                "SA" if row["is_adj"] == "1" else "NSA",
            ]
        )
        if name in INDICATORS:
            rows.append(
                {{
                    "indicator": name,
                    "category": category["cat_desc"],
                    "type": kind["dt_desc"],
                    "unit": kind["dt_unit"],
                    "period": periods[row["per_idx"]],
                    "value": row["val"],
                }}
            )

missing = set(INDICATORS) - {{row["indicator"] for row in rows}}
if missing:
    raise SystemExit(f"Not in the files: {{missing}}")

# 2. Prepare ----

# `date` is the first day of the month or quarter ("Nov-2026" or "Q3-2026").
month = (
    pl.when(pl.col("period").str.starts_with("Q"))
    .then(pl.col("period").str.slice(1, 1).cast(pl.Int32, strict=False) * 3 - 2)
    .otherwise(
        pl.col("period").str.head(3).replace_strict(
            dict(zip("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), range(1, 13))),
            default=None,
            return_dtype=pl.Int32,
        )
    )
)
data = (
    pl.DataFrame(rows)
    .with_columns(
        date=pl.date(pl.col("period").str.tail(4).cast(pl.Int32), month, 1),
        # Z means it rounds to zero. Other codes mean Census withholds the figure.
        value=pl.col("value")
        .replace({{"Z": "0", "(z)": "0", "(Z)": "0"}})
        .cast(pl.Float64, strict=False),
    )
    .drop_nulls("value")
    .filter(pl.col("date").dt.year().is_between(START_YEAR, END_YEAR))
    .drop("period")
    .sort(["indicator", "date"], descending=[False, True])
)
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)

{r_url}
# Program, category, data type, place, and SA or NSA (seasonally adjusted or not).
indicators <- c({r_names})
start_year <- {start}
end_year <- {end}

# 1. Fetch, keeping each raw file ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

section <- function(lines, name) {{
  # A section ends at a blank line.
  first <- match(name, lines) + 1
  blank <- which(lines == "")
  last <- min(blank[blank > first], length(lines) + 1) - 1
  # Keep "NA" and codes such as "001" as text.
  read.csv(text = lines[first:last], colClasses = "character", na.strings = character())
}}

fetch <- function(program) {{
  path <- file.path("data/raw", paste0("census_", program, ".{kind}"))
  request({r_address}) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
{r_member}  lines <- trimws(readLines({r_file}, warn = FALSE, encoding = "UTF-8"), "right")
  section(lines, "DATA") |>
    # Rows with an error type hold sampling errors, not estimates.
    filter(et_idx == "0") |>
    left_join(section(lines, "CATEGORIES"), by = "cat_idx") |>
    left_join(section(lines, "DATA TYPES"), by = "dt_idx") |>
    left_join(section(lines, "GEO LEVELS"), by = "geo_idx") |>
    left_join(section(lines, "TIME PERIODS"), by = "per_idx") |>
    mutate(
      adjusted = if_else(is_adj == "1", "SA", "NSA"),
      indicator = paste(program, cat_code, dt_code, geo_code, adjusted, sep = "/")
    ) |>
    filter(indicator %in% indicators)
}}

raw <- bind_rows(lapply(sort(unique(sub("/.*", "", indicators))), fetch))
missing <- setdiff(indicators, raw$indicator)
if (length(missing) > 0) stop("Not in the files: ", toString(missing))

# 2. Prepare ----

# `date` is the first day of the month or quarter ("Nov-2026" or "Q3-2026").
first_month <- c(setNames(1:12, month.abb), Q1 = 1, Q2 = 4, Q3 = 7, Q4 = 10)
data <- raw |>
  mutate(
    year = as.integer(sub(".*-", "", per_name)),
    date = as.Date(sprintf("%d-%02d-01", year, first_month[sub("-.*", "", per_name)])),
    # Z means it rounds to zero. Other codes mean Census withholds the figure.
    value = suppressWarnings(as.numeric(if_else(val %in% c("Z", "(z)", "(Z)"), "0", val)))
  ) |>
  filter(!is.na(value), between(year, start_year, end_year)) |>
  select(indicator, category = cat_desc, type = dt_desc, unit = dt_unit, value, date) |>
  arrange(indicator, desc(date))
print(data)
"""


# Census publishes zips. The archive keeps the file inside, so there the scripts skip
# this step.
UNZIP_PYTHON = """\
    with zipfile.ZipFile(path) as archive:
        member = next(n for n in archive.namelist() if n.endswith("-mf.csv"))
        text = archive.read(member).decode()
"""
UNZIP_R = """\
  member <- grep("-mf[.]csv$", unzip(path, list = TRUE)$Name, value = TRUE)
  file <- unzip(path, files = member, exdir = tempdir())
"""
# Pins is a class of our own, so a caller cannot send one.
STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
OVERWRITTEN = "Census overwrites the files, so a later run can give revised figures."


def _access(programs: list[str], pins: Pins | None) -> dict[str, str]:
    """The parts of the scripts that depend on where the files are."""
    if pins is None:
        return {
            "kind": "zip",
            "python_url": f'URL = "{URL}"',
            "python_address": "URL + program",
            "python_zipfile": "import zipfile\n",
            "python_text": UNZIP_PYTHON,
            "r_url": f'url <- "{URL}"',
            "r_address": "paste0(url, program)",
            "r_member": UNZIP_R,
            "r_file": "file",
        }
    urls = {
        p: pins.url(f"census-indicators-{p.lower()}", PROGRAMS[p].title)
        for p in programs
    }
    pairs = ",\n".join(f"  {p} = {json.dumps(url)}" for p, url in urls.items())
    return {
        "kind": "csv",
        "python_url": f"URLS = {json.dumps(urls, indent=4)}",
        "python_address": "URLS[program]",
        "python_zipfile": "",
        "python_text": '    text = path.read_text(encoding="utf-8")\n',
        "r_url": f"urls <- c(\n{pairs}\n)",
        "r_address": "urls[[program]]",
        "r_member": "",
        "r_file": "path",
    }


@validate_call(config=STRICT)
def indicator_scripts(
    indicators: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
    pins: Pins | None = None,
) -> ReproductionCode:
    names = read_names(indicators)
    if pins:
        end_year = end_year or pins.day.year
    start, end = read_years(start_year, end_year)
    programs = list(dict.fromkeys(name.split("/")[0] for name in names))
    header = (
        f"# {', '.join(PROGRAMS[p].title for p in programs)}, {start} to {end}\n"
        "# Written by UnitedStats (census_get_indicators) on "
        f"{datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: U.S. Census Bureau (no key)\n"
        "# Output: `data`, and the raw files in data/raw/\n"
    )
    values = {
        "header": header,
        **_access(programs, pins),
        "names": json.dumps(names, indent=4),
        "r_names": ", ".join(map(json.dumps, names)),
        "start": start,
        "end": end,
    }
    result = ReproductionCode(
        tool="census_get_indicators",
        source_url=" ".join(URL + program for program in programs),
        scripts=[
            Script(
                language="python", code=PYTHON.format(**values), packages=["polars"]
            ),
            Script(language="r", code=R.format(**values), packages=["dplyr", "httr2"]),
        ],
        notes=[
            (
                "Units: each row has its own in the column `unit`. "
                + ". ".join(f"{code}: {unit.lower()}" for code, unit in UNITS.items())
                + ". A category that starts with Annual Rate is at an annual rate."
            ),
            "An indicator that ends in SA is seasonally adjusted; NSA is not.",
            *(
                f"{program}: {newest_warning(program, 'the newest period')}"
                for program in programs
                if PROGRAMS[program].newest
            ),
            *survey_warnings(programs, start, end),
            *([] if pins else [OVERWRITTEN]),
            LICENCE,
        ],
    )
    return pins.fix(result) if pins else result
