"""Python and R scripts for the SNAP tools.

The files' addresses change, so each script finds its file on USDA's page. Places and
dates are checked against the tool's own rules, so nothing a caller types becomes code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.fna import constants
from unitedstats.fna.constants import COSTS_FILE, MONTHLY_FILE, NATION, PAGE
from unitedstats.fna.snap import (
    DEFINITION,
    Frequency,
    check_period,
    fiscal_year_of,
    resolve_places,
)
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON_START = """\
# {about}
# Written by UnitedStats ({tool}) on {today}
# Source: {agency} (no key)
# Output: `data`, and the raw file in data/raw/

# 0. Setup ----

{imports}

SITE = "https://www.fna.usda.gov"
PAGE = SITE + "{page}"
{settings}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def download(url):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


# 1. Fetch ----

# The number in the file's name changes with each release.
link = re.search(rf'href="[^"]*?(/sites/[^"]*/({{FILE}}))"', download(PAGE).decode())
if not link:
    raise SystemExit(f"{{PAGE}} no longer links to {{FILE}}")
path = raw_dir / link[2]
path.write_bytes(download(SITE + link[1]))

"""

R_START = """\
# {about}
# Written by UnitedStats ({tool}) on {today}
# Source: {agency} (no key)
# Output: `data`, and the raw file in data/raw/

# 0. Setup ----

library(dplyr)
library(httr2)
library(readxl)

site <- "https://www.fna.usda.gov"
page <- paste0(site, "{page}")
{settings}

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

download <- function(url, path) {{
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  path
}}

# 1. Fetch ----

# The number in the file's name changes with each release.
html <- paste(readLines(download(page, tempfile()), warn = FALSE), collapse = " ")
link <- regmatches(html, regexpr(paste0('/sites/[^"]*/', file_name), html))
if (length(link) == 0) stop(page, " no longer links to ", file_name)
path <- download(paste0(site, link), file.path("data/raw", basename(link)))

"""

PYTHON_SNAP = """\
# 2. Prepare ----

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def sheets(content, name):
    \"\"\"The rows of every sheet. Files up to fiscal 2019 are in the old Excel format.\"\"\"
    if name.endswith(".xlsx"):
        book = load_workbook(io.BytesIO(content), data_only=True)
        return [list(sheet.iter_rows(values_only=True)) for sheet in book.worksheets]
    book = xlrd.open_workbook(file_contents=content)
    return [[s.row_values(i) for i in range(s.nrows)] for s in book.sheets()]


def number(value):
    return float(value) if isinstance(value, (int, float)) else None


rows = []
with zipfile.ZipFile(path) as archive:
    years = {}
    for name in archive.namelist():
        if found := re.search(r"FY(\\d\\d)\\.xlsx?$", name):
            years[int(found[1]) + (1900 if int(found[1]) >= 69 else 2000)] = name
    last = min(LAST_YEAR or max(years), max(years))
    first = FIRST_YEAR or last - 4
    for year, name in years.items():
        if not first <= year <= last:
            continue
        for sheet in sheets(archive.read(name), name):
            # Files up to fiscal 2014 have the cost in the last column.
            cost = 5 if any(str(row[5]).strip() == "Cost" for row in sheet) else 3
            place, months = None, 0
            for row in sheet:
                label = str(row[0] or "").strip()
                # "Jan 2019 /2" points to a footnote.
                month = re.match(r"([A-Z][a-z]{2}) (\\d{4})\\b", label)
                if month and month[1] in MONTHS:
                    period = f"{month[2]}-{MONTHS.index(month[1]) + 1:02d}"
                elif label == "Total":
                    period = f"FY{year}"
                else:
                    if label:
                        place, months = label.replace("US Summary", "United States"), 0
                    continue
                figures = [number(row[i]) for i in (2, 1, cost)]
                if month and (figures[0] is not None or figures[2] is not None):
                    months += 1
                if place in PLACES and figures[0] is not None:
                    rows.append([place, period, *figures, 1 if month else months])

columns = ["place", "period", "persons", "households", "benefits", "months"]
data = pl.DataFrame(rows, schema=columns, orient="row").filter(
    pl.col("period").str.starts_with("FY") != MONTHLY
)
if START:
    data = data.filter(pl.col("period") >= START)
if END:
    data = data.filter(pl.col("period") <= END)
# People and households of a year are averages of its months; benefits are the total.
# A year with fewer than 12 `months` is not over: do not compare it with a full one.
data = data.sort(["period", "persons"], descending=True)
print(data)
"""

R_SNAP = """\
# 2. Prepare ----

members <- unzip(path, exdir = tempdir())
members <- members[grepl("FY[0-9]{2}[.]xlsx?$", members)]
years <- as.integer(sub(".*FY([0-9]{2})[.]xlsx?$", "\\\\1", members))
years <- years + ifelse(years >= 69, 1900, 2000)
last <- if (is.null(last_year)) max(years) else min(last_year, max(years))
first <- if (is.null(first_year)) last - 4 else first_year

number <- function(text) suppressWarnings(as.numeric(text))

read_sheet <- function(member, year, sheet) {
  raw <- suppressMessages(read_excel(
    member,
    sheet = sheet, range = cell_cols("A:F"), col_names = FALSE, col_types = "text"
  ))
  label <- trimws(coalesce(raw[[1]], ""))
  # "Jan 2019 /2" points to a footnote.
  month <- match(substr(label, 1, 3), month.abb)
  is_month <- !is.na(month) & grepl("^[A-Z][a-z]{2} [0-9]{4}( |$)", label)
  is_total <- label == "Total"
  # Every other label starts a new place, until the next one.
  is_place <- label != "" & !is_month & !is_total
  place <- c(NA, label[is_place])[cumsum(is_place) + 1]
  # Files up to fiscal 2014 have the cost in the last column.
  cost <- if (any(trimws(raw[[6]]) == "Cost", na.rm = TRUE)) 6 else 4
  persons <- number(raw[[3]])
  benefits <- number(raw[[cost]])
  counted <- is_month & (!is.na(persons) | !is.na(benefits))
  tibble(
    place = sub("US Summary", "United States", place),
    period = ifelse(
      is_total, paste0("FY", year), sprintf("%s-%02d", substr(label, 5, 8), month)
    ),
    persons = persons,
    households = number(raw[[2]]),
    benefits = benefits,
    months = ifelse(is_total, ave(as.integer(counted), cumsum(is_place), FUN = sum), 1)
  )[is_month | is_total, ]
}

data <- bind_rows(lapply(which(years >= first & years <= last), function(i) {
  sheets <- excel_sheets(members[i])
  bind_rows(lapply(sheets, function(s) read_sheet(members[i], years[i], s)))
})) |>
  filter(place %in% places, !is.na(persons), startsWith(period, "FY") != monthly)
if (!is.null(start)) data <- filter(data, period >= start)
if (!is.null(end)) data <- filter(data, period <= end)
# People and households of a year are averages of its months; benefits are the total.
# A year with fewer than 12 `months` is not over: do not compare it with a full one.
data <- arrange(data, desc(period), desc(persons))
print(data)
"""

PYTHON_COSTS = """\
# 2. Prepare ----

rows = []
for row in load_workbook(path, data_only=True).worksheets[0].iter_rows(values_only=True):
    # "1982 3]" points to a footnote.
    if re.fullmatch(r"\\d{4}( \\d\\])?", str(row[0]).strip()):
        rows.append([int(str(row[0])[:4]), *(float(value) for value in row[1:6])])
columns = ["fiscal_year", "persons_thousands", "benefit_per_person"]
# Benefits, other costs and the total are in millions of dollars.
columns += ["benefits", "other_costs", "total_costs"]
data = pl.DataFrame(rows, schema=columns, orient="row")
LAST = LAST_YEAR or data["fiscal_year"].max()
data = data.filter(
    pl.col("fiscal_year").is_between(FIRST_YEAR or LAST - 9, LAST)
).sort("fiscal_year", descending=True)
print(data)
"""

R_COSTS = """\
# 2. Prepare ----

raw <- suppressMessages(read_excel(path, col_names = FALSE, col_types = "text"))
# "1982 3]" points to a footnote.
raw <- raw[grepl("^[0-9]{4}( [0-9]\\\\])?$", trimws(raw[[1]])), ]
data <- tibble(
  fiscal_year = as.integer(substr(trimws(raw[[1]]), 1, 4)),
  persons_thousands = as.numeric(raw[[2]]),
  benefit_per_person = as.numeric(raw[[3]]),
  # In millions of dollars.
  benefits = as.numeric(raw[[4]]),
  other_costs = as.numeric(raw[[5]]),
  total_costs = as.numeric(raw[[6]])
)
last <- if (is.null(last_year)) max(data$fiscal_year) else last_year
first <- if (is.null(first_year)) last - 9 else first_year
data <- data |>
  filter(between(fiscal_year, first, last)) |>
  arrange(desc(fiscal_year))
print(data)
"""


def _r(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, list):
        return "c(" + ", ".join(map(json.dumps, value)) + ")"
    if isinstance(value, bool):
        return str(value).upper()
    # A pattern has backslashes, which json.dumps doubles as R needs.
    return json.dumps(value)


def _write(
    tool: str,
    about: str,
    settings: dict[str, object],
    imports: str,
    bodies: tuple[str, str],
    packages: list[str],
    notes: list[str],
) -> ReproductionCode:
    """`settings` has each value by its R name; Python has it in capitals."""
    header = {
        "about": about,
        "tool": tool,
        "today": f"{datetime.now(UTC):%Y-%m-%d}",
        "agency": constants.AGENCY,
        "page": PAGE.removeprefix(constants.SITE),
    }
    python = PYTHON_START.format(
        **header,
        imports=imports,
        settings="\n".join(
            f"{name.upper().replace('FILE_NAME', 'FILE')} = {value!r}"
            for name, value in settings.items()
        ),
    )
    r = R_START.format(
        **header,
        settings="\n".join(f"{name} <- {_r(v)}" for name, v in settings.items()),
    )
    return ReproductionCode(
        tool=tool,
        source_url=PAGE,
        scripts=[
            Script(language="python", code=python + bodies[0], packages=packages),
            Script(
                language="r", code=r + bodies[1], packages=["dplyr", "httr2", "readxl"]
            ),
        ],
        notes=[
            constants.LICENCE,
            (
                "USDA replaces the files every month, so a later run can give revised "
                "figures."
            ),
            *notes,
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def snap_scripts(
    places: list[str] | None = None,
    frequency: Frequency = "fiscal_year",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    names = resolve_places(places or [NATION])
    start = check_period(start, frequency, last=False)
    end = check_period(end, frequency, last=True)
    if start and end and start > end:
        raise InvalidInput("start is after end.")
    return _write(
        "fna_get_snap",
        "People, households and benefits in SNAP (food stamps)",
        {
            "file_name": MONTHLY_FILE,
            "places": names,
            "monthly": frequency == "month",
            "start": start,
            "end": end,
            "first_year": fiscal_year_of(start) if start else None,
            "last_year": fiscal_year_of(end) if end else None,
        },
        "import io\nimport re\nimport urllib.request\nimport zipfile\n"
        "from pathlib import Path\n\nimport polars as pl\nimport xlrd\n"
        "from openpyxl import load_workbook",
        (PYTHON_SNAP, R_SNAP),
        ["polars", "openpyxl", "xlrd"],
        [
            "Units: people and households are counts; benefits are dollars.",
            DEFINITION,
            "`months` is under 12 for a fiscal year that is not over.",
            (
                "Without a start, the scripts keep every period of the last five "
                "fiscal years."
            ),
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def cost_scripts(
    start_year: int | None = None, end_year: int | None = None
) -> ReproductionCode:
    if start_year and end_year and start_year > end_year:
        raise InvalidInput("start_year is after end_year.")
    return _write(
        "fna_get_snap_costs",
        "What SNAP (food stamps) costs the federal government",
        {"file_name": COSTS_FILE, "first_year": start_year, "last_year": end_year},
        "import re\nimport urllib.request\nfrom pathlib import Path\n\n"
        "import polars as pl\nfrom openpyxl import load_workbook",
        (PYTHON_COSTS, R_COSTS),
        ["polars", "openpyxl"],
        [
            (
                "Units: people in thousands; benefit_per_person in dollars per month; "
                "benefits, other_costs and total_costs in millions of dollars."
            ),
            DEFINITION,
        ],
    )
