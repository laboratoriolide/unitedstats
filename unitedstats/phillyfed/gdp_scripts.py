"""Python and R scripts for the past estimates of GDP growth.

Quarters are checked against a pattern before they are written, so nothing a caller
types can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.phillyfed import constants, gdp
from unitedstats.phillyfed.files import check_as_of
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
{header}
# 0. Setup ----

import io
import re
import urllib.request
import zipfile
from pathlib import Path

import openpyxl
import polars as pl

URL = "{url}"
# Empty means the last {default}.
QUARTERS = {quarters}
# One month, or None for the first three versions and the newest.
AS_OF = {as_of}
# True keeps every version whose growth changed.
EVERY_VERSION = {every_python}

# 1. Fetch, keeping the raw file ----

raw = Path("data/raw/routputMvQd.xlsx")
raw.parent.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(URL, headers={{"User-Agent": "unitedstats-script"}})
with urllib.request.urlopen(request, timeout=300) as response:
    raw.write_bytes(response.read())

# 2. Prepare ----

# openpyxl refuses the dates in the file's properties, so they are left out.
clean = io.BytesIO()
with zipfile.ZipFile(raw) as old, zipfile.ZipFile(clean, "w") as new:
    for name in old.namelist():
        if name != "docProps/core.xml":
            new.writestr(name, old.read(name))
sheet = openpyxl.load_workbook(clean, read_only=True).worksheets[0]
heading, *rows = sheet.iter_rows(values_only=True)


def month(column):
    # ROUTPUT65M11, the first column, is November 1965.
    year, number = map(int, re.fullmatch(r"ROUTPUT(\\d\\d)M(\\d+)", column).groups())
    return f"{{1900 + year if year >= 64 else 2000 + year}}-{{number:02d}}"


def growth(now, before):
    if now is None or before is None:
        return None
    return round(((now / before) ** 4 - 1) * 100, 1)


# Each column is the whole series as it stood in the middle of that month.
vintages = [month(column) for column in heading[1:]]
levels = {{
    row[0].replace(":", "-"): [None if v == "#N/A" else v for v in row[1:]]
    for row in rows
}}
names = list(levels)
column = vintages.index(AS_OF) if AS_OF else len(vintages) - 1
published = [quarter for quarter in names if levels[quarter][column] is not None]
records = []
for quarter in QUARTERS or published[-{default}:]:
    row = names.index(quarter)
    before = levels[names[row - 1]] if row else [None] * len(vintages)
    versions = [
        {{
            "quarter": quarter,
            "vintage": vintage,
            "growth": growth(now, previous),
            "level": round(now, 1),
        }}
        for vintage, now, previous in zip(vintages, levels[quarter], before)
        if now is not None
    ]
    if AS_OF:
        versions = [v for v in versions if v["vintage"] == AS_OF]
    elif EVERY_VERSION:
        versions = [
            new
            for old, new in zip([None, *versions], versions)
            if old is None or old["growth"] != new["growth"]
        ]
    else:
        versions = versions[:3] + versions[3:][-1:]
    records += versions

data = pl.DataFrame(records, infer_schema_length=None)
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(readxl)

url <- "{url}"
# Empty means the last {default}.
quarters <- c({r_quarters})
# One month, or NA for the first three versions and the newest.
as_of <- {r_as_of}
# TRUE keeps every version whose growth changed.
every_version <- {every_r}

# 1. Fetch, keeping the raw file ----

raw <- "data/raw/routputMvQd.xlsx"
dir.create(dirname(raw), recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_perform(path = raw)

# 2. Prepare ----

sheet <- read_excel(raw, na = "#N/A", guess_max = 5000)
names <- sub(":", "-", sheet[[1]])
levels <- vapply(sheet[-1], as.numeric, numeric(nrow(sheet)))

# ROUTPUT65M11, the first column, is November 1965. Each column is the whole series as it
# stood in the middle of that month.
year <- as.integer(sub("ROUTPUT([0-9]+)M.*", "\\\\1", colnames(levels)))
number <- as.integer(sub(".*M", "", colnames(levels)))
vintages <- sprintf("%d-%02d", if_else(year >= 64, 1900L, 2000L) + year, number)

column <- if (is.na(as_of)) length(vintages) else match(as_of, vintages)
if (length(quarters) == 0) {{
  quarters <- tail(names[!is.na(levels[, column])], {default})
}}

data <- bind_rows(lapply(quarters, function(quarter) {{
  row <- match(quarter, names)
  before <- if (row > 1) levels[row - 1, ] else rep(NA_real_, ncol(levels))
  versions <- tibble(
    quarter = quarter,
    vintage = vintages,
    growth = round(((levels[row, ] / before)^4 - 1) * 100, 1),
    level = round(levels[row, ], 1)
  ) |>
    filter(!is.na(level))
  if (!is.na(as_of)) {{
    filter(versions, vintage == as_of)
  }} else if (every_version) {{
    key <- as.character(versions$growth)
    filter(versions, row_number() == 1 | !(key %in% NA) & key != lag(key, default = ""))
  }} else {{
    filter(versions, row_number() <= 3 | row_number() == n())
  }}
}}))
print(data)
"""


@validate_call(config=ConfigDict(extra="forbid"))
def growth_scripts(
    quarters: list[str] | None = None,
    as_of: str | None = None,
    every_version: bool = False,
) -> ReproductionCode:
    wanted = gdp.check_quarters(quarters)
    check_as_of(as_of)
    if as_of and every_version:
        raise InvalidInput("Give as_of or every_version, not both.")
    header = (
        "# Growth of real GDP as BEA first estimated it, and as revised.\n"
        f"# Source: BEA, kept by the Philadelphia Fed, {constants.GDP_PAGE}\n"
        f"# Written by UnitedStats on {datetime.now(UTC):%Y-%m-%d}. No key needed.\n"
    )
    values = {
        "header": header,
        "url": constants.GDP_FILE,
        "default": constants.DEFAULT_QUARTERS,
        "quarters": json.dumps(wanted),
        "r_quarters": ", ".join(map(json.dumps, wanted)),
        "as_of": json.dumps(as_of) if as_of else "None",
        "r_as_of": json.dumps(as_of) if as_of else "NA_character_",
        "every_python": str(every_version),
        "every_r": str(every_version).upper(),
    }
    return ReproductionCode(
        tool="phillyfed_get_gdp_revisions",
        source_url=constants.GDP_FILE,
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(**values),
                packages=["openpyxl", "polars"],
            ),
            Script(
                language="r",
                code=R.format(**values),
                packages=["dplyr", "httr2", "readxl"],
            ),
        ],
        notes=[
            (
                "Units: growth is the percent change from the quarter before, at an "
                "annual rate. The level is in billions of dollars at an annual rate, "
                "seasonally adjusted, in the prices of the base year of its time."
            ),
            gdp.ROUNDING,
            "Do not compare the levels of two vintages: the base year may differ.",
            (
                "`vintage` is the month in whose middle a version stood. The first is "
                "usually BEA's advance estimate."
            ),
            "Before the vintage of December 1991 the measure is GNP.",
            constants.LICENCE,
            constants.NOTICE,
        ],
    )
