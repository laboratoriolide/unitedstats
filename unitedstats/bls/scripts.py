"""Python and R scripts for the BLS tools.

They call the v1 endpoint, which needs no key, so they run for anyone. The request
bodies are written into the script, with years resolved to numbers: run next year, it
still asks for the same years. Series IDs pass the client's pattern before they reach
the code, so nothing a caller types can become code.
"""

import json
from datetime import UTC, datetime
from typing import Any

from pydantic import ConfigDict, validate_call

from unitedstats.archive.pins import Pins
from unitedstats.bls import constants
from unitedstats.bls.catalogue import describe
from unitedstats.bls.client import resolve_request
from unitedstats.bls.series import BY_ID
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import ReproductionCode, Script

# Pins is a class of our own, so a caller cannot send one.
STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
FILE_ID = "bls-headline-series"

PYTHON = """\
{header}
# 0. Setup ----

import json
import urllib.request
from pathlib import Path

import polars as pl

URL = "{url}"
{python_fetch}
rows = []
for series in found:
    for row in series["data"]:
        codes = [note.get("code") for note in row["footnotes"]]
        rows.append(
            {{
                "series_id": series["seriesID"],
                "year": int(row["year"]),
                "period": row["period"],
                "value": row["value"],
                "preliminary": "P" in codes,
            }}
        )

# 2. Prepare ----

# BLS writes "-" where it publishes no value; it becomes null.
data = (
    pl.DataFrame(rows)
    .with_columns(pl.col("value").cast(pl.Float64, strict=False))
{python_years}    .sort(["series_id", "year", "period"], descending=[False, True, True])
)
{python_latest}print(data)
"""
FETCH_PYTHON = """\
REQUESTS = {requests}

# 1. Fetch, keeping each raw reply ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
found = []
for number, body in enumerate(REQUESTS, start=1):
    request = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        headers={{"Content-Type": "application/json", "User-Agent": "{agent}"}},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read()
    (raw_dir / f"bls_{{number}}.json").write_bytes(raw)
    reply = json.loads(raw)
    if reply["status"] != "REQUEST_SUCCEEDED":
        raise SystemExit(f"BLS did not process the request: {{reply['message']}}")
    found += reply["Results"]["series"]
"""
PINNED_PYTHON = """\
SERIES = {ids}
START_YEAR = {start}
END_YEAR = {end}

# 1. Fetch, keeping the raw file ----

path = Path("data/raw/bls_headline.json")
path.parent.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(URL, headers={{"User-Agent": "{agent}"}})
with urllib.request.urlopen(request, timeout=60) as response:
    path.write_bytes(response.read())
found = [s for s in json.loads(path.read_bytes())["series"] if s["seriesID"] in SERIES]
missing = set(SERIES) - {{series["seriesID"] for series in found if series["data"]}}
if missing:
    raise SystemExit(f"Not in the copy: {{missing}}")
"""
YEARS_PYTHON = '    .filter(pl.col("year").is_between(START_YEAR, END_YEAR))\n'

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

url <- "{url}"
{r_fetch}
rows <- lapply(found, function(series) {{
  bind_rows(lapply(series$data, function(row) {{
    codes <- unlist(lapply(row$footnotes, function(note) note$code))
    tibble(
      series_id = series$seriesID,
      year = as.integer(row$year),
      period = row$period,
      value = row$value,
      preliminary = "P" %in% codes
    )
  }}))
}})

# 2. Prepare ----

# BLS writes "-" where it publishes no value; it becomes NA.
data <- bind_rows(rows) |>
  mutate(value = suppressWarnings(as.numeric(value))) |>
{r_years}  arrange(series_id, desc(year), desc(period))
{r_latest}print(data)
"""
FETCH_R = """\
requests <- list(
{requests}
)

# 1. Fetch, keeping each raw reply ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

fetch <- function(number) {{
  path <- sprintf("data/raw/bls_%d.json", number)
  request(url) |>
    req_user_agent("{agent}") |>
    req_body_json(requests[[number]]) |>
    req_perform(path = path)
  reply <- read_json(path)
  if (reply$status != "REQUEST_SUCCEEDED") {{
    stop("BLS did not process the request: ", paste(reply$message, collapse = " "))
  }}
  reply$Results$series
}}
found <- unlist(lapply(seq_along(requests), fetch), recursive = FALSE)
"""
PINNED_R = """\
series_ids <- c({ids})
start_year <- {start}
end_year <- {end}

# 1. Fetch, keeping the raw file ----

path <- "data/raw/bls_headline.json"
dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("{agent}") |>
  req_perform(path = path)
found <- Filter(
  function(series) series$seriesID %in% series_ids && length(series$data) > 0,
  read_json(path)$series
)
missing <- setdiff(series_ids, vapply(found, function(s) s$seriesID, character(1)))
if (length(missing) > 0) stop("Not in the copy: ", toString(missing))
"""
YEARS_R = "  filter(between(year, start_year, end_year)) |>\n"

PYTHON_LATEST = """\
# Keep the most recent observation of each series.
data = data.group_by("series_id", maintain_order=True).first()
"""
R_LATEST = """\
# Keep the most recent observation of each series.
data <- slice_head(data, n = 1, by = series_id)
"""


def _bodies(ids: list[str], start: int, end: int) -> list[dict[str, Any]]:
    """The request, split to fit v1's limits on series and years per call."""
    tier = constants.V1
    return [
        {
            "seriesid": ids[i : i + tier.max_series],
            "startyear": str(year),
            "endyear": str(min(year + tier.max_years - 1, end)),
        }
        for i in range(0, len(ids), tier.max_series)
        for year in range(start, end + 1, tier.max_years)
    ]


def _r_body(body: dict[str, Any]) -> str:
    # I() keeps a single ID an array in the JSON.
    ids = ", ".join(f'"{s}"' for s in body["seriesid"])
    return (
        f"  list(\n    seriesid = I(c({ids})),\n"
        f'    startyear = "{body["startyear"]}",\n'
        f'    endyear = "{body["endyear"]}"\n  )'
    )


def _meaning(series_id: str) -> str:
    known = describe(series_id)
    if known is None:
        return (
            f"Units of {series_id}: this server does not know them. See its BLS page."
        )
    # None is for yearly wages, where it does not apply.
    adjusted = {
        True: ", seasonally adjusted",
        False: ", not seasonally adjusted",
        None: "",
    }
    return (
        f"Units of {series_id}, {known.title}: {known.units}"
        f"{adjusted[known.seasonally_adjusted]}."
    )


def _copy_url(pins: Pins, ids: list[str], start: int) -> str:
    """The address of the copy, which has fewer series and years than BLS."""
    other = [series_id for series_id in ids if series_id not in BY_ID]
    if other:
        raise InvalidInput(
            f"No dated copies are kept of {', '.join(other)}, only of "
            f"{', '.join(sorted(BY_ID))}."
        )
    first = pins.copy(FILE_ID, "BLS").retrieved_at.year - constants.V1.max_years + 1
    if start < first:
        raise InvalidInput(f"The copy starts in {first}. Ask for years from then on.")
    return pins.url(FILE_ID, "BLS")


def _scripts(
    tool: str, ids: list[str], start: int, end: int, pins: Pins | None, *, latest: bool
) -> ReproductionCode:
    bodies = _bodies(ids, start, end)
    url = _copy_url(pins, ids, start) if pins else constants.V1.url
    header = (
        f"# BLS series, {start} to {end}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: U.S. Bureau of Labor Statistics, Public Data API v1 (no key)\n"
        "# Output: `data`, and the raw replies in data/raw/\n"
    )
    agent = "unitedstats-script"
    if pins:
        years = {"start": start, "end": end, "agent": agent}
        fetch = (
            PINNED_PYTHON.format(ids=json.dumps(ids), **years),
            PINNED_R.format(ids=", ".join(map(json.dumps, ids)), **years),
        )
    else:
        fetch = (
            FETCH_PYTHON.format(requests=json.dumps(bodies, indent=4), agent=agent),
            FETCH_R.format(requests=",\n".join(map(_r_body, bodies)), agent=agent),
        )
    python = PYTHON.format(
        header=header,
        url=url,
        python_fetch=fetch[0],
        python_years=YEARS_PYTHON if pins else "",
        python_latest=PYTHON_LATEST if latest else "",
    )
    r = R.format(
        header=header,
        url=url,
        r_fetch=fetch[1],
        r_years=YEARS_R if pins else "",
        r_latest=R_LATEST if latest else "",
    )
    live = [
        "BLS revises recent values, so a later run can return different figures.",
        (
            f"Each run makes {len(bodies)} of the {constants.V1.queries_per_day} BLS "
            "queries a day allowed without a key."
        ),
    ]
    result = ReproductionCode(
        tool=tool,
        source_url=url,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2", "jsonlite"]),
        ],
        notes=[
            *map(_meaning, ids),
            *([] if pins else live),
            "`period` keeps the BLS code: M11 is November, Q03 the third quarter.",
        ],
    )
    return pins.fix(result) if pins else result


@validate_call(config=STRICT)
def series_scripts(
    series_ids: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
    pins: Pins | None = None,
) -> ReproductionCode:
    if pins:
        end_year = end_year or pins.day.year
    # V2's limits: whatever either tier of the tool accepts gets a script.
    request = resolve_request(series_ids, start_year, end_year, constants.V2)
    return _scripts("bls_get_series", *request, pins, latest=False)


@validate_call(config=STRICT)
def latest_scripts(series_ids: list[str], pins: Pins | None = None) -> ReproductionCode:
    year = pins.day.year if pins else None
    request = resolve_request(series_ids, None, year, constants.V2)
    return _scripts("bls_get_latest", *request, pins, latest=True)
