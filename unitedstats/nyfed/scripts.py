"""Python and R scripts for nyfed_get_rates.

Rates come from a fixed list and dates are parsed, so nothing a caller types can
become code.
"""

import json
from datetime import UTC, date, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.nyfed import constants
from unitedstats.nyfed.client import request_url, resolve_request
from unitedstats.nyfed.constants import RATES, RateId
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
{header}
# 0. Setup ----

import json
import urllib.request
from pathlib import Path

import polars as pl

URL = "{url}"
# Rate, address and the field that holds its value.
REQUESTS = {requests}

# 1. Fetch, keeping each raw reply ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def number(value):
    # The API writes "NA", or leaves the field out, where it publishes no value.
    return None if value in (None, "", "NA") else float(value)


rows = []
for rate, address, field in REQUESTS:
    request = urllib.request.Request(
        URL + address, headers={{"User-Agent": "unitedstats-script"}}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read()
    (raw_dir / f"nyfed_{{rate}}.json").write_bytes(raw)
    for row in json.loads(raw)["refRates"]:
        rows.append(
            {{
                "rate": rate,
                "date": row["effectiveDate"],
                "value": number(row.get(field)),
                "target_low": number(row.get("targetRateFrom")),
                "target_high": number(row.get("targetRateTo")),
                "volume_billions": number(row.get("volumeInBillions")),
            }}
        )

# 2. Prepare ----

schema = {{
    "rate": pl.String,
    "date": pl.String,
    "value": pl.Float64,
    "target_low": pl.Float64,
    "target_high": pl.Float64,
    "volume_billions": pl.Float64,
}}
data = (
    pl.DataFrame(rows, schema=schema)
    .with_columns(pl.col("date").str.to_date())
    .sort(["rate", "date"], descending=[False, True])
)
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

url <- "{url}"
# Rate, address and the field that holds its value.
requests <- list(
{requests}
)

# 1. Fetch, keeping each raw reply ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

# The API writes "NA", or leaves the field out, where it publishes no value.
number <- function(value) {{
  if (is.null(value) || value %in% c("", "NA")) NA_real_ else as.numeric(value)
}}

fetch <- function(item) {{
  path <- sprintf("data/raw/nyfed_%s.json", item[1])
  request(paste0(url, item[2])) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  bind_rows(lapply(read_json(path)$refRates, function(row) {{
    tibble(
      rate = item[1],
      date = as.Date(row$effectiveDate),
      value = number(row[[item[3]]]),
      target_low = number(row$targetRateFrom),
      target_high = number(row$targetRateTo),
      volume_billions = number(row$volumeInBillions)
    )
  }}))
}}

# 2. Prepare ----

data <- bind_rows(lapply(requests, fetch)) |>
  arrange(rate, desc(date))
print(data)
"""


@validate_call(config=ConfigDict(extra="forbid"))
def rates_scripts(
    rates: list[RateId], start_date: date | None = None, end_date: date | None = None
) -> ReproductionCode:
    names, start, end = resolve_request(rates, start_date, end_date)
    requests = [
        [
            name,
            request_url(RATES[name].path, start, end).removeprefix(constants.API),
            RATES[name].field,
        ]
        for name in names
    ]
    now = datetime.now(UTC)
    header = (
        f"# {', '.join(names)}, {f'{start} to {end}' if start else 'newest value'}\n"
        f"# Written by UnitedStats (nyfed_get_rates) on {now:%Y-%m-%d}\n"
        "# Source: Federal Reserve Bank of New York, Markets Data API (no key)\n"
        "# Terms: https://www.newyorkfed.org/privacy/termsofuse\n"
        "# Output: `data`, and the raw replies in data/raw/\n"
    )
    return ReproductionCode(
        tool="nyfed_get_rates",
        source_url=constants.API,
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(
                    header=header,
                    url=constants.API,
                    requests=json.dumps(requests, indent=4),
                ),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=R.format(
                    header=header,
                    url=constants.API,
                    requests=",\n".join(
                        f"  c({', '.join(json.dumps(part) for part in item)})"
                        for item in requests
                    ),
                ),
                packages=["dplyr", "httr2", "jsonlite"],
            ),
        ],
        notes=[
            *(f"Units of {n}, {RATES[n].title}: {RATES[n].units}." for n in names),
            constants.NOTICE.format(names=", ".join(names)),
            *constants.method_warnings(names, start, end),
            (
                "The scripts leave out percentiles, revision marks and footnotes. They "
                "are in the raw replies."
            ),
        ],
    )
