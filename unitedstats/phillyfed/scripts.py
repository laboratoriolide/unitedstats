"""Python and R scripts for the past payroll figures.

Months are checked against a pattern before they are written, so nothing a caller types
can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.phillyfed import client, constants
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
# Months whose jobs you want. Empty means the last {default}.
MONTHS = {months}
# The month of one report, or None for the first three reports and the newest.
AS_OF = {as_of}
# True keeps every version that changed.
EVERY_VERSION = {every_python}

# 1. Fetch, keeping the raw file ----

raw = Path("data/raw/employMvMd.xlsx")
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
heading, *rows = openpyxl.load_workbook(clean, read_only=True).worksheets[
    0
].iter_rows(values_only=True)


def release_month(column):
    # EMPLOY64M12, the first column, is December 1964.
    year, month = map(int, re.fullmatch(r"EMPLOY(\\d\\d)M(\\d+)", column).groups())
    return f"{{1900 + year if year >= 64 else 2000 + year}}-{{month:02d}}"


# Each column is the whole series as it stood that month. One that repeats the column
# before is a month without a jobs report.
all_months = [row[0].replace(":", "-") for row in rows]
releases = {{}}
standing = {{}}
previous = current = None
for number, column in enumerate(heading[1:], start=1):
    levels = [None if row[number] == "#N/A" else row[number] for row in rows]
    if levels != previous:
        current = release_month(column)
        releases[current] = dict(zip(all_months, levels))
    standing[release_month(column)] = current
    previous = levels

report = standing[AS_OF] if AS_OF else current
published = [m for m, level in releases[report].items() if level is not None]
records = []
for month in MONTHS or published[-{default}:]:
    before = all_months[max(0, all_months.index(month) - 1)]
    versions = []
    for release, jobs in releases.items():
        if jobs[month] is None:
            continue
        known = month != before and jobs[before] is not None
        versions.append(
            {{
                "month": month,
                "release": release,
                "release_number": len(versions) + 1,
                "change": round(jobs[month] - jobs[before]) if known else None,
                "level": round(jobs[month]),
            }}
        )
    if AS_OF:
        versions = [v for v in versions if v["release"] == report]
    elif EVERY_VERSION:
        versions = [
            new
            for old, new in zip([None, *versions], versions)
            if old is None
            or (old["change"], old["level"]) != (new["change"], new["level"])
        ]
    else:
        versions = versions[:3] + versions[3:][-1:]
    records += versions

# Thousands of jobs, seasonally adjusted.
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
# Months whose jobs you want. Empty means the last {default}.
months <- c({r_months})
# The month of one report, or NA for the first three reports and the newest.
as_of <- {r_as_of}
# TRUE keeps every version that changed.
every_version <- {every_r}

# 1. Fetch, keeping the raw file ----

raw <- "data/raw/employMvMd.xlsx"
dir.create(dirname(raw), recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_perform(path = raw)

# 2. Prepare ----

sheet <- read_excel(raw, na = "#N/A", guess_max = 5000)
all_months <- sub(":", "-", sheet[[1]])
levels <- vapply(sheet[-1], as.numeric, numeric(nrow(sheet)))

# EMPLOY64M12, the first column, is December 1964.
year <- as.integer(sub("EMPLOY([0-9]+)M.*", "\\\\1", colnames(levels)))
number <- as.integer(sub(".*M", "", colnames(levels)))
release <- sprintf("%d-%02d", if_else(year >= 64, 1900L, 2000L) + year, number)

# Each column is the whole series as it stood that month. One that repeats the column
# before is a month without a jobs report.
is_new <- vapply(seq_along(release), function(i) {{
  i == 1 || !identical(levels[, i], levels[, i - 1])
}}, logical(1))
column <- if (is.na(as_of)) {{
  max(which(is_new))
}} else {{
  max(which(is_new & release <= as_of))
}}
if (length(months) == 0) {{
  months <- tail(all_months[!is.na(levels[, column])], {default})
}}

data <- bind_rows(lapply(months, function(month) {{
  row <- match(month, all_months)
  before <- if (row > 1) levels[row - 1, ] else rep(NA_real_, ncol(levels))
  versions <- tibble(
    month = month,
    release = release,
    change = round(levels[row, ] - before),
    level = round(levels[row, ])
  ) |>
    filter(is_new, !is.na(level)) |>
    mutate(release_number = row_number(), .after = release)
  if (!is.na(as_of)) {{
    filter(versions, release == .env$release[column])
  }} else if (every_version) {{
    key <- paste(versions$change, versions$level)
    filter(versions, key != lag(key, default = ""))
  }} else {{
    filter(versions, release_number <= 3 | row_number() == n())
  }}
}}))
# Thousands of jobs, seasonally adjusted.
print(data)
"""


@validate_call(config=ConfigDict(extra="forbid"))
def revisions_scripts(
    months: list[str] | None = None,
    as_of: str | None = None,
    every_version: bool = False,
) -> ReproductionCode:
    wanted = client.check_months(months)
    client.check_as_of(as_of)
    if as_of and every_version:
        raise InvalidInput("Give as_of or every_version, not both.")
    header = (
        "# Payroll jobs as each jobs report first gave them, and as revised.\n"
        f"# Source: BLS, kept by the Philadelphia Fed, {constants.PAGE}\n"
        f"# Written by UnitedStats on {datetime.now(UTC):%Y-%m-%d}. No key needed.\n"
    )
    values = {
        "header": header,
        "url": constants.FILE,
        "default": constants.DEFAULT_MONTHS,
        "months": json.dumps(wanted),
        "r_months": ", ".join(map(json.dumps, wanted)),
        "as_of": json.dumps(as_of) if as_of else "None",
        "r_as_of": json.dumps(as_of) if as_of else "NA_character_",
        "every_python": str(every_version),
        "every_r": str(every_version).upper(),
    }
    return ReproductionCode(
        tool="phillyfed_get_payroll_revisions",
        source_url=constants.FILE,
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
            f"Units of level and change: {constants.UNITS}, seasonally adjusted.",
            (
                "`release` is the month in which a jobs report came out. A change takes "
                "both months from the same report."
            ),
            (
                "The Philadelphia Fed adds a report at the end of each month, so a later "
                "run can have a newer last version."
            ),
            constants.LICENCE,
            constants.NOTICE,
        ],
    )
