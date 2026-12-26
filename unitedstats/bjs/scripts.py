"""Python and R scripts for the crime tools.

The arguments are checked against the tools' own lists, so nothing a caller types
becomes code.
"""

import json
from datetime import UTC, datetime
from typing import Any

from pydantic import ConfigDict, validate_call

from unitedstats.bjs import constants, victims
from unitedstats.bjs.constants import (
    CRIMES,
    EDITIONS,
    FIRST_TREND_YEAR,
    HEADINGS,
    LAST_EARLIER,
    Characteristic,
    Crime,
    Measure,
)
from unitedstats.bjs.files import table_files
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
# {about}
# Written by UnitedStats ({tool}) on {today}
# Source: {agency} (no key)
# Report: {page}
# Output: `data`, and the raw file in data/raw/

# 0. Setup ----

import csv
import io
import re
import urllib.request
import zipfile
from pathlib import Path

import polars as pl
{imports}
URL = "{url}"
{settings}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)

# 1. Fetch ----

path = raw_dir / URL.rsplit("/", 1)[1]
request = urllib.request.Request(URL, headers={{"User-Agent": "unitedstats-script"}})
with urllib.request.urlopen(request, timeout=120) as response:
    path.write_bytes(response.read())

# 2. Prepare ----

YEAR = re.compile(r"(19|20)\\d\\d\\*?")


"""

PYTHON_READ = """\
def cells(name):
    \"\"\"The cells of one table of the report, as text.\"\"\"
    with zipfile.ZipFile(path) as archive:
        members = [m for m in archive.namelist() if m.endswith(name)]
        content = archive.read(members[0])
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252")
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text))]

"""

PYTHON_READ_WORKBOOK = """\
def cells(name):
    \"\"\"The cells of one table of the report, as text.\"\"\"
    with zipfile.ZipFile(path) as archive:
        members = [m for m in archive.namelist() if m.endswith(name)]
        book = load_workbook(io.BytesIO(archive.read(members[0])), data_only=True)
    rows = book.worksheets[0].iter_rows(values_only=True)
    return [["" if c is None else str(c).strip() for c in row] for row in rows]

"""

PYTHON_TABLE = """\

def figures(name):
    \"\"\"One row per label, column and year: the figure and BJS's mark after it.\"\"\"
    rows = cells(name)
    start = next(
        i for i, row in enumerate(rows) if sum(bool(YEAR.fullmatch(c)) for c in row) > 1
    )
    years = {j: int(c[:4]) for j, c in enumerate(rows[start]) if YEAR.fullmatch(c)}
    first, body = min(years), start + 1
    if "Number" in rows[body]:
        # Each year has a number and a rate.
        columns = [
            (j, c, years[max(k for k in years if k <= j)])
            for j, c in enumerate(rows[body])
            if c and j >= first
        ]
        body += 1
    else:
        above = {j: c for j, c in enumerate(rows[start - 1]) if j and c}
        columns = [
            (j, above[max(k for k in above if k <= j)] if above else "", year)
            for j, year in years.items()
        ]
    found, section = [], ""
    for row in rows[body:]:
        label = next((c for c in row[:first] if c), "")
        if re.match(r"Note:|Source:|\\*|[a-z]/", label):
            break
        if not any(row[first:]):
            section = label or section
            continue
        ends = [j for j, _, _ in columns[1:]] + [len(row)]
        for (j, column, year), end in zip(columns, ends):
            value = row[j].replace(",", "")
            mark = "".join(row[j + 1 : end]).replace("%", "").strip()
            names = [section, clean(label), clean(column), year]
            found.append([*names, float(value) if value not in ("", "--") else None, mark])
    schema = ["section", "label", "column", "year", "value", "mark"]
    return pl.DataFrame(found, schema=schema, orient="row", infer_schema_length=None)


def clean(text):
    \"\"\"Without the letters that point to notes: "Robbery/c", or "Robberyc".\"\"\"
    text = re.sub(r"/[a-z](,[a-z])*$", "", text).replace("\\u2013", "-")
    if text.startswith("Rate per"):
        return "Rate"
    return text[:-1] if text[:-1] in CRIMES and text not in CRIMES else text


keys = ["label", "column", "year"]
data = pl.concat(
    [
        figures(estimates).join(
            figures(errors).select(*keys, standard_error="value"),
            on=keys,
            how="left",
            validate="1:1",
        )
        for estimates, errors in TABLES
    ]
)
# The reports for 2021 to 2023 call the total of the property table only "Total".
is_total = (pl.col("label") == "Total") & pl.col("column").is_in(["Rate", "Number"])
label = pl.when(is_total).then(pl.lit("Total property crime")).otherwise("label")
data = (
    data.with_columns(label=label)
    .filter(pl.col(KEEP_BY).is_in(KEEP), pl.col("column").is_in(COLUMNS))
    .with_columns(margin_of_error=pl.col("standard_error") * 1.96)
    .sort(["column", "label", "year"], descending=[False, False, True])
)
print(data)
"""

PYTHON_TREND = """\

rows = cells(TABLE)
start = next(i for i, row in enumerate(rows) if row[0] == "Year")
rates = [j for j, c in enumerate(rows[start]) if c.startswith("Rate per")]
errors = [j for j, c in enumerate(rows[start]) if c == "Standard error"]


def number(text):
    # BJS gives no estimate for 2006.
    return None if text in ("", "--") else float(text)


found = []
for row in rows[start + 1 :]:
    if YEAR.fullmatch(row[0]) and FIRST_YEAR <= int(row[0][:4]) <= LAST_YEAR:
        for counted, j, k in zip(("all", "reported to police"), rates, errors):
            mark = "".join(row[j + 1 : k])
            found.append([int(row[0][:4]), counted, number(row[j]), number(row[k]), mark])
columns = ["year", "counted", "value", "standard_error", "mark"]
data = (
    pl.DataFrame(found, schema=columns, orient="row", infer_schema_length=None)
    .with_columns(margin_of_error=pl.col("standard_error") * 1.96)
    .sort(["year", "counted"], descending=[True, False])
)
print(data)
"""

R = """\
# {about}
# Written by UnitedStats ({tool}) on {today}
# Source: {agency} (no key)
# Report: {page}
# Output: `data`, and the raw file in data/raw/

# 0. Setup ----

library(dplyr)
library(httr2)
{imports}
url <- "{url}"
{settings}

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

# 1. Fetch ----

path <- file.path("data/raw", basename(url))
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_perform(path = path)
members <- unzip(path, exdir = tempdir())

# 2. Prepare ----

"""

R_READ = """\
# The cells of one table of the report, as text.
cells <- function(name) {
  member <- members[endsWith(members, name)][1]
  text <- rawToChar(readBin(member, "raw", file.size(member)))
  if (!validUTF8(text)) text <- iconv(text, "windows-1252", "UTF-8")
  Encoding(text) <- "UTF-8"
  table <- read.csv(
    text = sub("^\\ufeff", "", text), header = FALSE, colClasses = "character",
    na.strings = character(), encoding = "UTF-8"
  )
  matrix(trimws(as.matrix(table)), nrow(table))
}

"""

R_READ_WORKBOOK = """\
# The cells of one table of the report, as text.
cells <- function(name) {
  member <- members[endsWith(members, name)][1]
  table <- suppressMessages(
    read_excel(member, col_names = FALSE, col_types = "text")
  )
  text <- trimws(as.matrix(table))
  text[is.na(text)] <- ""
  matrix(text, nrow(table))
}

"""

R_TABLE = """\
# Without the letters that point to notes: "Robbery/c", or "Robberyc".
clean <- function(text) {
  text <- gsub("\\u2013", "-", sub("/[a-z](,[a-z])*$", "", text))
  text[startsWith(text, "Rate per")] <- "Rate"
  shorter <- substr(text, 1, nchar(text) - 1)
  ifelse(shorter %in% crimes & !text %in% crimes, shorter, text)
}

# One row per label, column and year: the figure and BJS's mark after it.
figures <- function(name) {
  x <- cells(name)
  is_year <- matrix(grepl("^(19|20)[0-9]{2}\\\\*?$", x), nrow(x))
  start <- which(rowSums(is_year) > 1)[1]
  columns <- which(is_year[start, ])
  first <- columns[1]
  years <- as.integer(substr(x[start, columns], 1, 4))
  body <- start + 1
  if (any(x[body, ] == "Number")) {
    # Each year has a number and a rate.
    at <- columns
    columns <- which(x[body, ] != "" & seq_len(ncol(x)) >= first)
    years <- years[findInterval(columns, at)]
    over <- x[body, columns]
    body <- body + 1
  } else {
    above <- setdiff(which(x[start - 1, ] != ""), 1)
    over <- rep("", length(columns))
    if (length(above)) over <- x[start - 1, above[findInterval(columns, above)]]
  }
  x <- x[body:nrow(x), ]
  label <- apply(x[, seq_len(first - 1), drop = FALSE], 1, function(row) {
    c(row[row != ""], "")[1]
  })
  last <- which(grepl("^(Note:|Source:|[*]|[a-z]/)", label))[1] - 1
  x <- x[seq_len(last), ]
  label <- label[seq_len(last)]
  is_section <- rowSums(x[, first:ncol(x)] != "") == 0 & label != ""
  section <- c("", label[is_section])[cumsum(is_section) + 1]
  ends <- c(columns[-1] - 1, ncol(x))
  bind_rows(lapply(seq_along(columns), function(i) {
    after <- setdiff(columns[i]:ends[i], columns[i])
    tibble(
      section = section,
      label = clean(label),
      column = clean(over[i]),
      year = years[i],
      value = suppressWarnings(as.numeric(gsub(",", "", x[, columns[i]]))),
      mark = trimws(gsub("%", "", apply(x[, after, drop = FALSE], 1, paste, collapse = "")))
    )[!is_section & label != "", ]
  }))
}

data <- bind_rows(lapply(tables, function(pair) {
  errors <- figures(pair[2]) |>
    select(label, column, year, standard_error = value)
  left_join(figures(pair[1]), errors, by = join_by(label, column, year))
})) |>
  # The reports for 2021 to 2023 call the total of the property table only "Total".
  mutate(label = if_else(
    label == "Total" & column %in% c("Rate", "Number"), "Total property crime", label
  )) |>
  filter(.data[[keep_by]] %in% keep, column %in% columns) |>
  mutate(margin_of_error = standard_error * 1.96) |>
  arrange(column, label, desc(year))
print(data)
"""

R_TREND = """\
x <- cells(table)
start <- which(x[, 1] == "Year")[1]
rates <- which(startsWith(x[start, ], "Rate per"))
errors <- which(x[start, ] == "Standard error")
x <- x[grepl("^(19|20)[0-9]{2}[*]?$", x[, 1]), ]
# BJS gives no estimate for 2006, so its figures become NA.
number <- function(text) suppressWarnings(as.numeric(text))
data <- bind_rows(lapply(1:2, function(i) {
  after <- (rates[i] + 1):(errors[i] - 1)
  tibble(
    year = as.integer(substr(x[, 1], 1, 4)),
    counted = c("all", "reported to police")[i],
    value = number(x[, rates[i]]),
    standard_error = number(x[, errors[i]]),
    mark = apply(x[, after, drop = FALSE], 1, paste, collapse = "")
  )
})) |>
  filter(between(year, first_year, last_year)) |>
  mutate(margin_of_error = standard_error * 1.96) |>
  arrange(desc(year), counted)
print(data)
"""


def _r(value: Any) -> str:
    if isinstance(value, list):
        kind = "list" if value and isinstance(value[0], list) else "c"
        return f"{kind}(" + ", ".join(map(_r, value)) + ")"
    if isinstance(value, int):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def _write(
    tool: str,
    about: str,
    year: int,
    settings: dict[str, Any],
    bodies: tuple[str, str],
    notes: list[str],
) -> ReproductionCode:
    """`settings` has each value by its R name; Python has it in capitals."""
    edition = EDITIONS[year]
    workbook = edition.survey == "redesigned"
    header = {
        "about": about,
        "tool": tool,
        "today": f"{datetime.now(UTC):%Y-%m-%d}",
        "agency": constants.AGENCY,
        "page": edition.page,
        "url": edition.file,
    }
    python = PYTHON.format(
        **header,
        imports="from openpyxl import load_workbook\n" if workbook else "",
        settings="\n".join(f"{k.upper()} = {v!r}" for k, v in settings.items()),
    )
    r = R.format(
        **header,
        imports="library(readxl)\n" if workbook else "",
        settings="\n".join(f"{k} <- {_r(v)}" for k, v in settings.items()),
    )
    if workbook:
        python = python.replace("import csv\n", "")
    return ReproductionCode(
        tool=tool,
        source_url=edition.page,
        scripts=[
            Script(
                language="python",
                code=python
                + (PYTHON_READ_WORKBOOK if workbook else PYTHON_READ)
                + bodies[0],
                packages=["polars", *(["openpyxl"] if workbook else [])],
            ),
            Script(
                language="r",
                code=r + (R_READ_WORKBOOK if workbook else R_READ) + bodies[1],
                packages=["dplyr", "httr2", *(["readxl"] if workbook else [])],
            ),
        ],
        notes=[
            constants.LICENCE,
            victims.COVERAGE,
            (
                "margin_of_error is 1.96 standard errors: the 95 percent level. In "
                "`mark`, a dagger is a difference from the comparison year that BJS "
                "found significant at 95 percent, a double dagger at 90 percent, and an "
                "exclamation mark means to use the figure with caution."
            ),
            *notes,
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def victimization_scripts(
    crimes: list[Crime] | None = None,
    measure: Measure = "rate",
    report_year: int | None = None,
) -> ReproductionCode:
    year, chosen = victims.choose(crimes, measure, report_year)
    tables = [
        list(table_files(EDITIONS[year], name))
        for name in victims.tables_for(chosen, measure)
    ]
    units = dict.fromkeys(victims.unit(crime, measure) for crime in chosen)
    return _write(
        "bjs_get_victimization",
        "Crime in the National Crime Victimization Survey, by kind",
        year,
        {
            "tables": tables,
            "crimes": list(CRIMES),
            "keep_by": "label",
            "keep": chosen,
            "columns": ["" if measure == "percent_reported" else measure.capitalize()],
        },
        (PYTHON_TABLE, R_TABLE),
        [
            f"Units: {'; '.join(units)}. The kind of crime is in `label`.",
            victims.REDESIGN if year > LAST_EARLIER else victims.EARLIER,
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def group_scripts(
    by: Characteristic, report_year: int | None = None
) -> ReproductionCode:
    year = victims.group_report(report_year)
    residence = by == "residence"
    name = "residence" if residence else "groups"
    columns = ["Total violent crime", "Violent crime excluding simple assault"]
    if residence:
        columns.append("Total property crime")
    return _write(
        "bjs_get_victimization_by_group",
        "Rates of victimization by characteristics of the victims",
        year,
        {
            "tables": [list(table_files(EDITIONS[year], name))],
            "crimes": list(CRIMES),
            "keep_by": "section",
            "keep": ["", *([] if residence else [HEADINGS[by]])],
            "columns": columns,
        },
        (PYTHON_TABLE, R_TABLE),
        [
            (
                f"Units: {victims.PER_PERSON}; property crime {victims.PER_HOUSEHOLD}. "
                "The group is in `label` and the kind of crime in `column`."
            ),
            victims.EARLIER,
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def trend_scripts(
    start_year: int | None = None, end_year: int | None = None
) -> ReproductionCode:
    first, last = victims.trend_years(start_year, end_year)
    edition = EDITIONS[LAST_EARLIER]
    return _write(
        "bjs_get_violent_crime_trend",
        f"Rate of violent victimization since {FIRST_TREND_YEAR}",
        LAST_EARLIER,
        {
            "table": table_files(edition, "trend")[0],
            "first_year": first,
            "last_year": last,
        },
        (PYTHON_TREND, R_TREND),
        [f"Units: {victims.PER_PERSON}.", victims.EARLIER],
    )
