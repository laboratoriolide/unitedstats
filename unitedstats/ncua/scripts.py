"""Python and R scripts for the totals of credit unions.

Places and dates are checked against the tool's own rules, so nothing a caller types
becomes code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.fdic.constants import STATES
from unitedstats.ncua import constants, units
from unitedstats.ncua.constants import NATION, PAGE, Frequency
from unitedstats.reproduce.schemas import ReproductionCode, Script

HEADER = """\
# Credit unions, their members, assets, deposits, loans and net income
# Written by UnitedStats (ncua_get_credit_union_totals) on {today}
# Source: {agency} (no key)
# Output: `data`, and the raw files in data/raw/

# 0. Setup ----

"""

PYTHON = """\
import re
import urllib.request
import zipfile
from pathlib import Path

import polars as pl

PAGE = "{page}"
PLACES = {{
{places}
}}
FIRST, LAST, ENDS_WITH, NEWEST = "{first}", "{last}", "{ends_with}", {count}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def download(url):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.read()


# 1. Fetch ----

files = {{}}
for path in re.findall(
    r'(/files/[^"]*/(?:call-report-data-|QCR|5300Data)[^"/]*[.]zip)"',
    download(PAGE).decode("utf-8", "replace"),
    re.IGNORECASE,
):
    # The file of June 2013 is 5300Data0613Final.zip.
    day = re.sub("5300Data|[^0-9]", "", path.rsplit("/", 1)[1])
    day = day if len(day) == 6 else f"20{{day[2:]}}{{day[:2]}}"
    quarter = f"{{day[:4]}}-Q{{int(day[4:]) // 3}}"
    if FIRST <= quarter <= LAST and quarter.endswith(ENDS_WITH):
        files[quarter] = "https://ncua.gov" + path
quarters = sorted(files, reverse=True)[:NEWEST]
if not quarters:
    raise SystemExit(f"{{PAGE}} has no file for these dates")

# 2. Prepare ----

parts = []
for quarter in quarters:
    path = raw_dir / files[quarter].rsplit("/", 1)[1]
    path.write_bytes(download(files[quarter]))
    tables = {{}}
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            if member.lower() in ("foicu.txt", "fs220.txt", "fs220a.txt"):
                text = archive.read(member).decode("cp1252", "replace")
                table = pl.read_csv(text.encode(), infer_schema=False)
                tables[member.lower()] = table.rename(str.upper)
    # NCUA changed how it counts states in 2022.
    state = "CHARTERSTATE" if quarter >= "{charter_state_from}" else "STATE"
    insured = (
        tables["foicu.txt"]
        .select("CU_NUMBER", "CU_TYPE", quarter=pl.lit(quarter), place=state)
        # Type 3 has no federal insurance, and NCUA's totals leave it out.
        .filter(pl.col("CU_TYPE").is_in(["1", "2"]))
        .join(tables["fs220.txt"], on="CU_NUMBER", validate="1:1")
        .join(tables["fs220a.txt"], on="CU_NUMBER", validate="1:1")
    )
    parts += [insured, insured.with_columns(place=pl.lit("US"))]


def total(column):
    return pl.col(column).cast(pl.Float64).sum().cast(pl.Int64)


data = (
    pl.concat(parts, how="diagonal")
    .filter(pl.col("place").is_in(list(PLACES)))
    .group_by("quarter", pl.col("place").replace(PLACES))
    .agg(
        credit_unions=pl.len(),
        federal=(pl.col("CU_TYPE") == "1").sum(),
        state_chartered=(pl.col("CU_TYPE") == "2").sum(),
        members=total("ACCT_083"),
        assets=total("ACCT_010"),
        shares_and_deposits=total("ACCT_018"),
        loans=total("ACCT_025B"),
        # Since January 1.
        net_income_year_to_date=total("ACCT_661A"),
    )
    .sort(["quarter", "assets"], descending=True)
)
print(data)
"""

R = """\
library(dplyr)
library(httr2)

page <- "{page}"
places <- c(
{places}
)
first <- "{first}"
last <- "{last}"
ends_with <- "{ends_with}"
newest <- {count}

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

download <- function(url, path) {{
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  path
}}

# 1. Fetch ----

html <- paste(readLines(download(page, tempfile()), warn = FALSE), collapse = " ")
pattern <- '/files/[^"]*/(call-report-data-|QCR|5300Data)[^"/]*[.]zip(?=")'
found <- gregexpr(pattern, html, ignore.case = TRUE, perl = TRUE)
links <- regmatches(html, found)[[1]]
day <- gsub("5300Data|[^0-9]", "", basename(links))
# The file of June 2013 is 5300Data0613Final.zip.
day <- ifelse(nchar(day) == 6, day, paste0("20", substr(day, 3, 4), substr(day, 1, 2)))
files <- tibble(
  url = paste0("https://ncua.gov", links),
  quarter = paste0(substr(day, 1, 4), "-Q", as.integer(substr(day, 5, 6)) %/% 3)
) |>
  filter(quarter >= first, quarter <= last, endsWith(quarter, ends_with)) |>
  arrange(desc(quarter)) |>
  slice_head(n = newest)
if (nrow(files) == 0) stop(page, " has no file for these dates")

# 2. Prepare ----

read_table <- function(path, name) {{
  members <- unzip(path, list = TRUE)$Name
  member <- unzip(path, members[tolower(members) == name], exdir = tempfile())
  read.csv(member, colClasses = "character", fileEncoding = "windows-1252") |>
    rename_with(toupper)
}}

read_quarter <- function(url, quarter) {{
  path <- download(url, file.path("data/raw", basename(url)))
  # NCUA changed how it counts states in 2022.
  state <- if (quarter >= "{charter_state_from}") "CHARTERSTATE" else "STATE"
  read_table(path, "foicu.txt") |>
    select(CU_NUMBER, CU_TYPE, place = all_of(state)) |>
    mutate(quarter = quarter) |>
    # Type 3 has no federal insurance, and NCUA's totals leave it out.
    filter(CU_TYPE %in% c("1", "2")) |>
    inner_join(read_table(path, "fs220.txt"), by = "CU_NUMBER") |>
    inner_join(read_table(path, "fs220a.txt"), by = "CU_NUMBER")
}}

total <- function(column) sum(as.numeric(column), na.rm = TRUE)

insured <- bind_rows(Map(read_quarter, files$url, files$quarter))
data <- bind_rows(insured, mutate(insured, place = "US")) |>
  filter(place %in% names(places)) |>
  mutate(place = unname(places[place])) |>
  group_by(quarter, place) |>
  summarise(
    credit_unions = n(),
    federal = sum(CU_TYPE == "1"),
    state_chartered = sum(CU_TYPE == "2"),
    members = total(ACCT_083),
    assets = total(ACCT_010),
    shares_and_deposits = total(ACCT_018),
    loans = total(ACCT_025B),
    # Since January 1.
    net_income_year_to_date = total(ACCT_661A),
    .groups = "drop"
  ) |>
  arrange(desc(quarter), desc(assets))
print(data, width = Inf)
"""


@validate_call(config=ConfigDict(extra="forbid"))
def totals_scripts(
    places: list[str] | None = None,
    frequency: Frequency = "quarter",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    names = units.resolve_places(places or [NATION])
    first, last = units.check_span(start, end)
    codes = {name: code for code, name in STATES.items()} | {NATION: "US"}

    def write(template: str, pair: str) -> str:
        pairs = [pair.format(codes[name], json.dumps(name)) for name in names]
        return (HEADER + template).format(
            today=f"{datetime.now(UTC):%Y-%m-%d}",
            agency=constants.AGENCY,
            page=PAGE,
            places=",\n".join(pairs),
            first=first or constants.FIRST_QUARTER,
            last=last or "9999",
            ends_with="Q4" if frequency == "year" else "",
            count=units.default_count(first, names),
            charter_state_from=constants.CHARTER_STATE_FROM,
        )

    return ReproductionCode(
        tool="ncua_get_credit_union_totals",
        source_url=PAGE,
        scripts=[
            Script(
                language="python",
                code=write(PYTHON, '    "{}": {}'),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=write(R, "  {} = {}"),
                packages=["dplyr", "httr2"],
            ),
        ],
        notes=[
            constants.LICENCE,
            "Units: members are persons, once per credit union; amounts are dollars.",
            "Only federally insured credit unions, as in NCUA's own summaries.",
            units.NET_INCOME,
            units.NOMINAL,
            *([] if names == [NATION] else [units.IN_THE_STATE, units.STATE_BREAK]),
            units.LOANS_BREAK,
            units.AS_PUBLISHED,
        ],
    )
