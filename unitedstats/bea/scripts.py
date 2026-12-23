"""Python and R scripts for the BEA tools.

They call the same API with the reader's own key, taken from BEA_API_KEY and never
written into the script. The table, the lines and the area names are checked first, so
nothing a caller types can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.bea import constants, request
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

# Both scripts drop the part of the reply that repeats the request, because it holds the
# key, before they save it.
PYTHON_FETCH = """\
{header}
# 0. Setup ----

import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

import polars as pl

KEY = os.environ["BEA_API_KEY"]
URL = "{url}"
REQUEST = {request}
{settings}
# 1. Fetch, keeping the raw reply without the key ----

query = urllib.parse.urlencode({{"UserID": KEY, **REQUEST}})
request = urllib.request.Request(
    f"{{URL}}?{{query}}", headers={{"User-Agent": "unitedstats-script"}}
)
with urllib.request.urlopen(request, timeout=120) as response:
    results = json.load(response)["BEAAPI"].get("Results", {{}})
if not results.get("Data"):
    raise SystemExit(f"BEA sent no data: {{results.get('Error')}}")
raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
(raw_dir / "bea_{table}.json").write_text(json.dumps(results))

# 2. Prepare ----

"""

R_FETCH = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

key <- Sys.getenv("BEA_API_KEY")
url <- "{url}"
{settings}
# 1. Fetch, keeping the raw reply without the key ----

reply <- request(url) |>
  req_user_agent("unitedstats-script") |>
  req_url_query(
    UserID = key,
{request}
  ) |>
  req_perform() |>
  resp_body_string() |>
  fromJSON()
results <- reply$BEAAPI$Results
if (is.null(results$Data)) {{
  stop("BEA sent no data: ", toJSON(results$Error, auto_unbox = TRUE))
}}
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
write_json(results, "data/raw/bea_{table}.json", auto_unbox = TRUE)

# 2. Prepare ----

"""

PYTHON_NATIONAL = """\
data = pl.DataFrame(
    [
        {{
            "line": int(row["LineNumber"]),
            "label": row["LineDescription"],
            "series_code": row["SeriesCode"],
            # 2026Q3 becomes 2026-Q3, and 2026M11 becomes 2026-11.
            "period": row["TimePeriod"].replace("Q", "-Q").replace("M", "-"),
            "value": row["DataValue"].replace(",", ""),
        }}
        for row in results["Data"]
        if not LINES or int(row["LineNumber"]) in LINES
    ]
).with_columns(pl.col("value").cast(pl.Float64, strict=False))
{keep}data = data.sort(["line", "period"], descending=[False, True])
print(data)
"""

R_NATIONAL = """\
data <- as_tibble(results$Data) |>
  transmute(
    line = as.integer(LineNumber),
    label = LineDescription,
    series_code = SeriesCode,
    # 2026Q3 becomes 2026-Q3, and 2026M11 becomes 2026-11.
    period = sub("M", "-", sub("Q", "-Q", TimePeriod)),
    value = suppressWarnings(as.numeric(gsub(",", "", DataValue)))
  ) |>
  filter(length(lines) == 0 | line %in% lines)
{keep}data <- arrange(data, line, desc(period))
print(data)
"""

PYTHON_STATE = """\
# BEA writes codes such as (NA) where it gives no number; they become null.
data = (
    pl.DataFrame(
        [
            {{
                "area": row["GeoName"].rstrip(" *"),
                "period": row["TimePeriod"].replace("Q", "-Q"),
                "value": row["DataValue"].replace(",", ""),
            }}
            for row in results["Data"]
        ]
    )
    .with_columns(pl.col("value").cast(pl.Float64, strict=False))
    .filter(pl.col("area").is_in(AREAS))
    .sort(["area", "period"])
)
{change}{keep}data = data.sort(["period", "value"], descending=True, nulls_last=True)
print(data)
"""

R_STATE = """\
# BEA writes codes such as (NA) where it gives no number; they become NA.
data <- as_tibble(results$Data) |>
  transmute(
    area = sub("[ *]+$", "", GeoName),
    period = sub("Q", "-Q", TimePeriod),
    value = suppressWarnings(as.numeric(gsub(",", "", DataValue)))
  ) |>
  filter(area %in% areas) |>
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


def _result(
    tool: str,
    table: str,
    params: dict[str, str],
    settings: tuple[str, str],
    bodies: tuple[str, str],
    notes: list[str],
) -> ReproductionCode:
    header = (
        f"# BEA table {table}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: U.S. Bureau of Economic Analysis, BEA Data API\n"
        f"# Needs your own free key in BEA_API_KEY: {constants.SIGNUP_URL}\n"
        "# Output: `data`, and the raw reply in data/raw/\n"
    )
    shared = {"header": header, "url": constants.API_URL, "table": table}
    params = {"method": "GetData", **params, "ResultFormat": "JSON"}
    python = PYTHON_FETCH.format(
        **shared,
        request=json.dumps(params, indent=4).replace('"\n}', '",\n}'),
        settings=settings[0],
    )
    r = R_FETCH.format(
        **shared,
        request=",\n".join(f'    {k} = "{v}"' for k, v in params.items()),
        settings=settings[1],
    )
    return ReproductionCode(
        tool=tool,
        source_url=constants.API_URL,
        scripts=[
            Script(language="python", code=python + bodies[0], packages=["polars"]),
            Script(
                language="r",
                code=r + bodies[1],
                packages=["dplyr", "httr2", "jsonlite"],
            ),
        ],
        notes=[
            f"The scripts need a free BEA key in BEA_API_KEY: {constants.SIGNUP_URL}",
            (
                "BEA revises these figures, so a later run can return others. Keep "
                "data/raw/ to repeat today's result."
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
    r_lines = ", ".join(map(str, chosen))
    return _result(
        "bea_get_table",
        table,
        {
            "datasetname": "NIPA",
            "TableName": table,
            "Frequency": frequency,
            "Year": "ALL",
        },
        (
            f"LINES = {chosen}  # an empty list keeps every line\n",
            f"lines <- c({r_lines})  # an empty vector keeps every line\n",
        ),
        (
            PYTHON_NATIONAL.format(keep=keep_python),
            R_NATIONAL.format(keep=keep_r),
        ),
        ["Units are in the tool's result."],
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
    table = request.regional_table(table)
    keep_python, keep_r = _keep(request.window(last_n, start_year, end_year))
    python_areas = json.dumps(areas, indent=4).replace('"\n]', '",\n]')
    r_areas = "c(\n" + ",\n".join(f'  "{a}"' for a in areas) + "\n)"
    return _result(
        "bea_get_state_data",
        table,
        {
            "datasetname": "Regional",
            "TableName": table,
            "LineCode": str(line),
            "GeoFips": "STATE",
            "Year": "ALL",
        },
        (f"AREAS = {python_areas}\n", f"areas <- {r_areas}\n"),
        (
            PYTHON_STATE.format(
                change=PYTHON_CHANGE if percent_change else "", keep=keep_python
            ),
            R_STATE.format(change=R_CHANGE if percent_change else "", keep=keep_r),
        ),
        ["The scripts list areas from highest to lowest value."],
    )
