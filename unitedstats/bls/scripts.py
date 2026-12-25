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

from unitedstats.bls import constants
from unitedstats.bls.catalogue import describe
from unitedstats.bls.client import resolve_request
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

PYTHON = """\
{header}
# 0. Setup ----

import json
import urllib.request
from pathlib import Path

import polars as pl

URL = "{url}"
REQUESTS = {requests}

# 1. Fetch, keeping each raw reply ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
rows = []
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
    for series in reply["Results"]["series"]:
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
    .sort(["series_id", "year", "period"], descending=[False, True, True])
)
{python_latest}print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

url <- "{url}"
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
  bind_rows(lapply(reply$Results$series, function(series) {{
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
  }}))
}}

# 2. Prepare ----

# BLS writes "-" where it publishes no value; it becomes NA.
data <- bind_rows(lapply(seq_along(requests), fetch)) |>
  mutate(value = suppressWarnings(as.numeric(value))) |>
  arrange(series_id, desc(year), desc(period))
{r_latest}print(data)
"""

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


def _scripts(
    tool: str, ids: list[str], start: int, end: int, *, latest: bool
) -> ReproductionCode:
    bodies = _bodies(ids, start, end)
    header = (
        f"# BLS series, {start} to {end}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: U.S. Bureau of Labor Statistics, Public Data API v1 (no key)\n"
        "# Output: `data`, and the raw replies in data/raw/\n"
    )
    shared = {"header": header, "url": constants.V1.url, "agent": "unitedstats-script"}
    python = PYTHON.format(
        **shared,
        requests=json.dumps(bodies, indent=4),
        python_latest=PYTHON_LATEST if latest else "",
    )
    r = R.format(
        **shared,
        requests=",\n".join(_r_body(b) for b in bodies),
        r_latest=R_LATEST if latest else "",
    )
    return ReproductionCode(
        tool=tool,
        source_url=constants.V1.url,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2", "jsonlite"]),
        ],
        notes=[
            *map(_meaning, ids),
            "BLS revises recent values, so a later run can return different figures.",
            (
                f"Each run makes {len(bodies)} of the {constants.V1.queries_per_day} BLS "
                "queries a day allowed without a key."
            ),
            "`period` keeps the BLS code: M11 is November, Q03 the third quarter.",
        ],
    )


@validate_call(config=STRICT)
def series_scripts(
    series_ids: list[str],
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    # V2's limits: whatever either tier of the tool accepts gets a script.
    request = resolve_request(series_ids, start_year, end_year, constants.V2)
    return _scripts("bls_get_series", *request, latest=False)


@validate_call(config=STRICT)
def latest_scripts(series_ids: list[str]) -> ReproductionCode:
    request = resolve_request(series_ids, None, None, constants.V2)
    return _scripts("bls_get_latest", *request, latest=True)
