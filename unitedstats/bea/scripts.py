"""Python and R scripts for the BEA tools.

They download the same published files, which need no key. The table, the lines and
the area names are checked first, so nothing a caller types can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.bea import constants, request
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

PYTHON_NATIONAL = """\
{header}
# 0. Setup ----

import csv
import urllib.request
from pathlib import Path

import polars as pl

URL = "{url}"
TABLE = "{table}"
LINES = {lines}  # an empty list keeps every line
FREQUENCY = "{frequency}"

# 1. Download, keeping the raw files ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def download(name):
    path = raw_dir / name
    request = urllib.request.Request(
        URL + name, headers={{"User-Agent": "unitedstats-script"}}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        path.write_bytes(response.read())
    return path


register_path = download("SeriesRegister.txt")
values_path = download(f"NipaData{{FREQUENCY}}.txt")

# 2. Find the series on each line of the table ----

places = []
with open(register_path, encoding="utf-8-sig", newline="") as file:
    for row in csv.DictReader(file):
        for place in row["TableId:LineNo"].split("|"):
            table, _, line = place.partition(":")
            if table == TABLE and (not LINES or int(line) in LINES):
                places.append(
                    {{
                        "line": int(line),
                        "label": row["SeriesLabel"],
                        "series_code": row["%SeriesCode"],
                    }}
                )
series = pl.DataFrame(places)

# 3. Read the values ----

data = (
    pl.read_csv(values_path, infer_schema=False)
    .rename({{"%SeriesCode": "series_code", "Period": "period", "Value": "value"}})
    .join(series, on="series_code")
    .with_columns(
        # 2026Q3 becomes 2026-Q3, and 2026M11 becomes 2026-11.
        pl.col("period").str.replace("Q", "-Q").str.replace("M", "-"),
        pl.col("value").str.replace_all(",", "").cast(pl.Float64, strict=False),
    )
    .select("line", "label", "series_code", "period", "value")
)
{keep}data = data.sort(["line", "period"], descending=[False, True])
print(data)
"""

R_NATIONAL = """\
{header}
# 0. Setup ----

library(dplyr)

url <- "{url}"
table_id <- "{table}"
lines <- {lines}  # an empty vector keeps every line
frequency <- "{frequency}"

# 1. Download, keeping the raw files ----

options(timeout = 300)
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

download <- function(name) {{
  path <- file.path("data/raw", name)
  download.file(paste0(url, name), path, mode = "wb", quiet = TRUE)
  path
}}

register_path <- download("SeriesRegister.txt")
values_path <- download(paste0("NipaData", frequency, ".txt"))

# 2. Find the series on each line of the table ----

register <- read.csv(register_path, colClasses = "character", check.names = FALSE)
places <- strsplit(register[["TableId:LineNo"]], "|", fixed = TRUE)
row <- rep(seq_along(places), lengths(places))
series <- tibble(
  place = unlist(places),
  label = register$SeriesLabel[row],
  series_code = register[["%SeriesCode"]][row]
) |>
  filter(startsWith(place, paste0(table_id, ":"))) |>
  mutate(line = as.integer(sub(".*:", "", place))) |>
  filter(length(lines) == 0 | line %in% lines)

# 3. Read the values ----

data <- read.csv(values_path, colClasses = "character", check.names = FALSE) |>
  as_tibble() |>
  rename(series_code = "%SeriesCode", period = Period, value = Value) |>
  inner_join(series, by = "series_code", relationship = "many-to-many") |>
  mutate(
    # 2026Q3 becomes 2026-Q3, and 2026M11 becomes 2026-11.
    period = sub("M", "-", sub("Q", "-Q", period)),
    value = suppressWarnings(as.numeric(gsub(",", "", value)))
  ) |>
  select(line, label, series_code, period, value)
{keep}data <- arrange(data, line, desc(period))
print(data)
"""

PYTHON_STATE = """\
{header}
# 0. Setup ----

import csv
import io
import urllib.request
import zipfile
from pathlib import Path

import polars as pl

URL = "{url}"
TABLE = "{table}"
LINE = "{line}"
AREAS = {areas}

# 1. Download, keeping the raw file ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
path = raw_dir / URL.split("/")[-1]
request = urllib.request.Request(URL, headers={{"User-Agent": "unitedstats-script"}})
with urllib.request.urlopen(request, timeout=120) as response:
    path.write_bytes(response.read())

# 2. Read the line ----

with zipfile.ZipFile(path) as archive:
    # State-only tables end in _STATE; the rest have one file with every area.
    name = next(
        n
        for n in archive.namelist()
        if n.startswith((f"{{TABLE}}__ALL_AREAS_", f"{{TABLE}}_STATE_"))
    )
    text = archive.read(name).decode("utf-8-sig")
rows = csv.reader(io.StringIO(text), skipinitialspace=True)
header = next(rows)
records = []
for row in rows:
    # The last rows of the file are notes, with a single cell.
    if len(row) != len(header) or row[4].strip() != LINE:
        continue
    area = row[1].rstrip(" *")
    if area in AREAS:
        for period, value in zip(header[8:], row[8:]):
            records.append(
                {{"area": area, "period": period.replace(":", "-"), "value": value}}
            )

# 3. Prepare ----

# BEA writes codes such as (NA) where it gives no number; they become null.
data = (
    pl.DataFrame(records)
    .with_columns(pl.col("value").str.strip_chars().cast(pl.Float64, strict=False))
    .sort(["area", "period"])
)
{change}{keep}data = data.sort(["period", "value"], descending=True, nulls_last=True)
print(data)
"""

R_STATE = """\
{header}
# 0. Setup ----

library(dplyr)

url <- "{url}"
table_id <- "{table}"
line <- "{line}"
areas <- {areas}

# 1. Download, keeping the raw file ----

options(timeout = 300)
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
path <- file.path("data/raw", basename(url))
download.file(url, path, mode = "wb", quiet = TRUE)

# 2. Read the line ----

# State-only tables end in _STATE; the rest have one file with every area.
files <- unzip(path, list = TRUE)$Name
name <- grep(paste0("^", table_id, "_(_ALL_AREAS|STATE)_"), files, value = TRUE)
text <- readLines(unz(path, name[1]), warn = FALSE)
closeAllConnections()
# Data rows start with a space and a quoted area code; the notes do not.
rows <- sub("^ ", "", text[c(TRUE, startsWith(text[-1], " \\""))])
wide <- read.csv(
  text = rows,
  colClasses = "character", check.names = FALSE, strip.white = TRUE
)
wide$area <- sub("[ *]+$", "", wide$GeoName)
wide <- wide[wide$LineCode == line & wide$area %in% areas, ]

# 3. Prepare ----

# BEA writes codes such as (NA) where it gives no number; they become NA.
periods <- setdiff(names(wide)[-(1:8)], "area")
data <- bind_rows(lapply(periods, function(name) {{
  tibble(
    area = wide$area,
    period = sub(":", "-", name),
    value = suppressWarnings(as.numeric(wide[[name]]))
  )
}})) |>
  arrange(area, period)
{change}{keep}data <- arrange(data, desc(period), desc(value))
print(data)
"""

PYTHON_CHANGE = """\
# Percent change from the period before.
data = data.with_columns(
    (100 * (pl.col("value") / pl.col("value").shift(1).over("area") - 1))
    .round(1)
    .alias("percent_change")
)
"""
R_CHANGE = """\
# Percent change from the period before.
data <- data |>
  mutate(percent_change = round(100 * (value / lag(value) - 1), 1), .by = area)
"""


def _keep(window: request.Window) -> tuple[str, str]:
    """Python and R lines that keep the periods the tool returns."""
    if window.start_year is None and window.end_year is None:
        n = window.last_n
        return (
            (
                f'# Keep the newest periods.\nnewest = data["period"].unique().sort()'
                f'[-{n}:]\ndata = data.filter(pl.col("period").is_in(newest.to_list()))\n'
            ),
            (
                f"# Keep the newest periods.\nnewest <- tail(sort(unique(data$period)), {n})"
                "\ndata <- filter(data, period %in% newest)\n"
            ),
        )
    first, last = window.start_year or 0, window.end_year or 9999
    return (
        (
            "# Keep the years asked for.\n"
            'year = pl.col("period").str.slice(0, 4).cast(pl.Int32)\n'
            f"data = data.filter(year.is_between({first}, {last}))\n"
        ),
        (
            "# Keep the years asked for.\n"
            "data <- data |>\n"
            f"  filter(between(as.integer(substr(period, 1, 4)), {first}, {last}))\n"
        ),
    )


def _header(tool: str, table: str) -> str:
    return (
        f"# BEA table {table}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: U.S. Bureau of Economic Analysis, published files (no key)\n"
        "# Output: `data`, and the raw files in data/raw/\n"
    )


def _result(
    tool: str, url: str, python: str, r: str, notes: list[str]
) -> ReproductionCode:
    return ReproductionCode(
        tool=tool,
        source_url=url,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr"]),
        ],
        notes=[
            (
                "BEA overwrites these files, so a later run can return revised figures. "
                "Keep data/raw/ to repeat today's result."
            ),
            *notes,
        ],
    )


@validate_call(config=STRICT)
def table_scripts(
    table: str,
    lines: list[int] | None = None,
    frequency: constants.Frequency = "Q",
    last_n: int = 4,
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    table = request.national_table(table)
    chosen = sorted(set(lines or []))
    keep_python, keep_r = _keep(request.window(last_n, start_year, end_year))
    shared = {
        "header": _header("bea_get_table", table),
        "url": constants.NATIONAL_URL,
        "table": table,
        "frequency": frequency,
    }
    r_lines = ", ".join(map(str, chosen))
    return _result(
        "bea_get_table",
        constants.NATIONAL_URL,
        PYTHON_NATIONAL.format(**shared, lines=chosen, keep=keep_python),
        R_NATIONAL.format(**shared, lines=f"c({r_lines})", keep=keep_r),
        ["The file of values is 12 to 37 MB. Units are in the tool's result."],
    )


@validate_call(config=STRICT)
def state_scripts(
    table: str,
    line: int,
    states: list[str] | None = None,
    last_n: int = 1,
    start_year: int | None = None,
    end_year: int | None = None,
    percent_change: bool = False,
) -> ReproductionCode:
    areas = request.areas(states) or list(constants.STATES.values())
    table, zip_name = request.regional_table(table)
    url = f"{constants.REGIONAL_URL}{zip_name}.zip"
    keep_python, keep_r = _keep(request.window(last_n, start_year, end_year))
    shared = {
        "header": _header("bea_get_state_data", table),
        "url": url,
        "table": table,
        "line": line,
    }
    python_areas = json.dumps(areas, indent=4).replace('"\n]', '",\n]')
    r_areas = "c(\n" + ",\n".join(f'  "{a}"' for a in areas) + "\n)"
    return _result(
        "bea_get_state_data",
        url,
        PYTHON_STATE.format(
            **shared,
            areas=python_areas,
            change=PYTHON_CHANGE if percent_change else "",
            keep=keep_python,
        ),
        R_STATE.format(
            **shared,
            areas=r_areas,
            change=R_CHANGE if percent_change else "",
            keep=keep_r,
        ),
        ["The scripts list areas from highest to lowest value."],
    )
