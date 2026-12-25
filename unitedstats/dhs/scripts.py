"""Python and R scripts for the DHS tools.

They return every country, because only the live table shows how a name is printed.
So no text from the caller reaches the code: only years and fixed choices.
"""

from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.dhs import constants, countries, encounters, yearbook
from unitedstats.dhs.constants import (
    BORDERS,
    CLASS_TABLE,
    ENCOUNTERS_PAGE,
    TABLES,
    Border,
    Measure,
    Table,
)
from unitedstats.dhs.encounters import Frequency
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")
EVERY = "The scripts return every country; the tool returns the ones you name. Filter `data` by name."

TABLE_PYTHON = """\
{header}
# 0. Setup ----

import re
import urllib.request
from html import unescape
from pathlib import Path

import polars as pl

URL = "{url}"

# 1. Fetch, keeping the page as published ----

path = Path("data/raw/{file}")
path.parent.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(URL, headers={{"User-Agent": "unitedstats-script"}})
with urllib.request.urlopen(request, timeout=120) as response:
    path.write_bytes(response.read())

# 2. Prepare ----

page = path.read_text(encoding="utf-8")
tables = []
for table in re.findall(r"<table.*?</table>", page, re.S):
    rows = [
        [
            " ".join(unescape(re.sub(r"<[^>]+>", "", cell)).split())
            for cell in re.findall(r"<t[dh]\\b[^>]*>(.*?)</t[dh]>", row, re.S)
        ]
        for row in re.findall(r"<tr.*?</tr>", table, re.S)
    ]
    tables.append(rows)
# The page has one table by region and one by country.
rows = next(rows for rows in tables if rows[0][0] == "Country of birth")

data = (
    pl.DataFrame(rows[1:], schema=["country", *rows[0][1:]], orient="row")
    .unpivot(index="country", variable_name="{column}", value_name="persons")
    .with_columns(
        pl.col("persons").str.replace_all(",", "").cast(pl.Int64, strict=False)
    )
{keep}    .sort("country", "{column}")
)
print(data)
"""
TABLE_R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(xml2)

url <- "{url}"

# 1. Fetch, keeping the page as published ----

path <- "data/raw/{file}"
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_perform(path = path)

# 2. Prepare ----

# The page has one table by region and one by country.
tables <- xml_find_all(read_html(path, encoding = "UTF-8"), "//table")
first <- vapply(tables, \\(t) xml_text(xml_find_first(t, ".//th"), trim = TRUE), "")
rows <- xml_find_all(tables[[which(first == "Country of birth")[1]]], ".//tr")
cells <- lapply(rows, \\(row) xml_text(xml_find_all(row, "./td|./th"), trim = TRUE))
columns <- cells[[1]][-1]

data <- lapply(cells[-1], \\(cell) {{
  data.frame(
    country = cell[1],
    {column} = columns,
    persons = suppressWarnings(as.integer(gsub(",", "", cell[-1])))
  )
}}) |>
  bind_rows() |>
{keep}  arrange(country, {column})
print(data)
"""
ENCOUNTERS_PYTHON = """\
{header}
# 0. Setup ----

import re
import urllib.request
from pathlib import Path
from urllib.parse import urljoin

import polars as pl

PAGE = "{page}"
START = {start}  # first fiscal year; None takes every year of the newest file
MONTHS = "OCT NOV DEC JAN FEB MAR APR MAY JUN JUL AUG SEP".split()


def fetch(url):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.read()


# 1. Find the files, newest first ----

LINK = '{link}'
NAME = "{name}"
files = []
for link in set(re.findall(LINK, fetch(PAGE).decode("utf-8"))):
    url = urljoin(PAGE, link)
    # CBP's robots.txt closes this folder to programs.
    if "{closed}" in url:
        continue
    name = re.fullmatch(NAME, url.rsplit("/", 1)[1])
    if name is None or not url.startswith("{site}"):
        raise ValueError(f"Unexpected name or address: {{url}}")
    first, last, month, suffix = name.groups()
    # A name without a month is a complete fiscal year. Of two files of one month, the
    # one with the higher number at the end is the newest.
    month = MONTHS.index((month or "sep")[:3].upper())
    files.append((2000 + int(last), month, int(suffix or -1), url, 2000 + int(first)))
files.sort(reverse=True)

# 2. Fetch, keeping the files as published ----

# Each fiscal year comes from the newest file that has it.
start = START or files[0][-1]
oldest = files[0][0] + 1
folder = Path("data/raw")
folder.mkdir(parents=True, exist_ok=True)
parts = []
for *_, url, first in files:
    if first >= oldest or oldest <= start:
        continue
    path = folder / url.rsplit("/", 1)[1]
    path.write_bytes(fetch(url))
    year = pl.col("Fiscal Year").str.slice(0, 4).cast(pl.Int64)
    parts.append(
        pl.read_csv(path, infer_schema_length=0)
        .with_columns(year.alias("fiscal_year"))
        .filter(pl.col("fiscal_year").is_between(start, oldest - 1))
    )
    oldest = first

# 3. Prepare ----

month = pl.col("Month (abbv)").replace_strict(
    MONTHS, [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9], return_dtype=pl.Int64
)
count = pl.col("Encounter Count").str.replace_all(",", "").cast(pl.Int64)
kind = pl.col("Encounter Type")
data = (
    pl.concat(parts, how="diagonal")
{border}    .with_columns(month=month, count=count)
    .with_columns(year=pl.col("fiscal_year") - (pl.col("month") > 9).cast(pl.Int64))
    .with_columns(
        period={period},
        citizenship=pl.col("Citizenship").str.strip_chars(),
    )
    .group_by("citizenship", "period")
    .agg(
        encounters=pl.col("count").sum(),
        apprehensions=pl.col("count").filter(kind == "Apprehensions").sum(),
        inadmissibles=pl.col("count").filter(kind == "Inadmissibles").sum(),
        expulsions=pl.col("count").filter(kind == "Expulsions").sum(),
    )
    .sort("citizenship", "period")
)
print(data)
"""
ENCOUNTERS_R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(xml2)

page_url <- "{page}"
start <- {start} # first fiscal year; NULL takes every year of the newest file
months <- c("OCT", "NOV", "DEC", "JAN", "FEB", "MAR",
            "APR", "MAY", "JUN", "JUL", "AUG", "SEP")

# 1. Find the files, newest first ----

page <- request(page_url) |>
  req_user_agent("unitedstats-script") |>
  req_perform() |>
  resp_body_string()
link <- '{link}'
name <- "{name}"
links <- regmatches(page, gregexpr(link, page, perl = TRUE))[[1]]
links <- unique(url_absolute(sub(link, "\\\\1", links, perl = TRUE), page_url))
# CBP's robots.txt closes this folder to programs.
links <- links[!grepl("{closed}", links, fixed = TRUE)]
understood <- grepl(paste0("^", name, "$"), basename(links), perl = TRUE) &
  startsWith(links, "{site}")
if (!all(understood)) stop("Unexpected name or address: ", links[!understood][1])
part <- function(n) sub(name, paste0("\\\\", n), basename(links), perl = TRUE)
month <- toupper(substr(part(3), 1, 3))
month[month == ""] <- "SEP" # a name without a month is a complete fiscal year
files <- data.frame(
  url = links,
  first = 2000 + as.integer(part(1)),
  last = 2000 + as.integer(part(2)),
  month = match(month, months),
  suffix = coalesce(as.integer(part(4)), -1L)
) |>
  # Of two files of one month, the higher number at the end is the newest.
  arrange(desc(last), desc(month), desc(suffix), desc(url))

# 2. Fetch, keeping the files as published ----

# Each fiscal year comes from the newest file that has it.
if (is.null(start)) start <- files$first[1]
oldest <- files$last[1] + 1
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
parts <- list()
for (i in seq_len(nrow(files))) {{
  if (files$first[i] >= oldest || oldest <= start) next
  path <- file.path("data/raw", basename(files$url[i]))
  request(files$url[i]) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  parts[[length(parts) + 1]] <- read.csv(path, colClasses = "character") |>
    mutate(fiscal_year = as.integer(substr(Fiscal.Year, 1, 4))) |>
    filter(fiscal_year >= start, fiscal_year < oldest)
  oldest <- files$first[i]
}}

# 3. Prepare ----

data <- bind_rows(parts) |>
{border}  mutate(
    month = c(10:12, 1:9)[match(Month..abbv., months)],
    year = fiscal_year - (month > 9),
    period = {period},
    citizenship = trimws(Citizenship),
    count = as.integer(gsub(",", "", Encounter.Count))
  ) |>
  summarise(
    encounters = sum(count),
    apprehensions = sum(count[Encounter.Type == "Apprehensions"]),
    inadmissibles = sum(count[Encounter.Type == "Inadmissibles"]),
    expulsions = sum(count[Encounter.Type == "Expulsions"]),
    .by = c(citizenship, period)
  ) |>
  arrange(citizenship, period)
print(data)
"""


def _header(title: str, tool: str, url: str) -> str:
    return (
        f"# {title}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: {url}\n"
        "# Output: `data`, and what was downloaded in data/raw/\n"
    )


def _table(
    tool: str, table: Table, column: str, keep: tuple[str, str], note: str
) -> ReproductionCode:
    shared = {
        "header": _header(f"DHS: {table.title}", tool, table.url),
        "url": table.url,
        "file": f"dhs_yearbook_{constants.EDITION}_table{table.number}.html",
        "column": column,
    }
    return ReproductionCode(
        tool=tool,
        source_url=table.url,
        scripts=[
            Script(
                language="python",
                code=TABLE_PYTHON.format(**shared, keep=keep[0]),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=TABLE_R.format(**shared, keep=keep[1]),
                packages=["dplyr", "httr2", "xml2"],
            ),
        ],
        notes=["Units: people.", note, f"{EVERY} Regions are left out."],
    )


@validate_call(config=STRICT)
def immigration_scripts(
    measure: Measure,
    countries: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    _check(countries)
    first, last = start_year or 0, end_year or 9999
    return _table(
        "dhs_get_immigration",
        TABLES[measure],
        "fiscal_year",
        (
            (
                '    .with_columns(pl.col("fiscal_year").cast(pl.Int64))\n'
                f'    .filter(pl.col("fiscal_year").is_between({first}, {last}))\n'
            ),
            (
                "  mutate(fiscal_year = as.integer(fiscal_year)) |>\n"
                f"  filter(between(fiscal_year, {first}, {last})) |>\n"
            ),
        ),
        yearbook.note(measure),
    )


@validate_call(config=STRICT)
def class_scripts(countries: list[str] | None = None) -> ReproductionCode:
    _check(countries)
    return _table(
        "dhs_get_green_card_classes",
        CLASS_TABLE,
        "class_of_admission",
        ("", ""),
        yearbook.note("permanent_residents"),
    )


@validate_call(config=STRICT)
def encounter_scripts(
    citizenships: list[str] | None = None,
    border: Border = "all",
    frequency: Frequency = "fiscal_year",
    start_fiscal_year: int | None = None,
) -> ReproductionCode:
    _check(citizenships)
    tool, name = "dhs_get_border_encounters", BORDERS[border]
    monthly, everywhere = frequency == "month", border == "all"
    shared = {
        "header": _header(
            f"CBP encounters by citizenship, {name}", tool, ENCOUNTERS_PAGE
        ),
        "page": ENCOUNTERS_PAGE,
        "closed": constants.CLOSED_FOLDER,
        "site": constants.CBP,
        "link": encounters.LINK,
        "name": encounters.NAME,
    }
    python = ENCOUNTERS_PYTHON.format(
        **shared,
        start=start_fiscal_year,
        border=""
        if everywhere
        else f'    .filter(pl.col("Land Border Region") == "{name}")\n',
        period=(
            'pl.format("{}-{}", "year", pl.col("month").cast(pl.String).str.zfill(2))'
            if monthly
            else 'pl.format("FY{}", "fiscal_year")'
        ),
    )
    r = ENCOUNTERS_R.format(
        **shared,
        start=start_fiscal_year or "NULL",
        border="" if everywhere else f'  filter(Land.Border.Region == "{name}") |>\n',
        period=(
            'sprintf("%d-%02d", as.integer(year), as.integer(month))'
            if monthly
            else 'paste0("FY", fiscal_year)'
        ),
    )
    return ReproductionCode(
        tool=tool,
        source_url=ENCOUNTERS_PAGE,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2", "xml2"]),
        ],
        notes=[
            "Units: encounters.",
            encounters.NOTE,
            f"{EVERY} There is no Total row.",
            (
                "A period in which a citizenship has no encounters has no row; the "
                "tool shows 0."
            ),
        ],
    )


def _check(names: list[str] | None) -> None:
    # `countries` is also an argument of the builders above.
    countries.check(names)
