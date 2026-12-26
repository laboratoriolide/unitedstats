"""Python and R scripts for the Drought Monitor tools.

Every place, date and level is checked against this module's own lists or parsed, so
nothing the caller types is copied into a script.
"""

import json
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import ReproductionCode, Script
from unitedstats.usdm import client, constants, places
from unitedstats.usdm.client import Frequency, Order
from unitedstats.usdm.constants import LEVELS, MEASURES, Counting, Level, Measure

PYTHON = """\
{header}
# 0. Setup ----

import urllib.request
from pathlib import Path

import polars as pl

URLS = {urls}
# The levels, from no dryness to exceptional drought (D4).
COLUMNS = {columns}

# 1. Fetch, keeping each raw answer ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
tables = []
for number, url in enumerate(URLS, start=1):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    path = raw_dir / f"drought_{{number}}.csv"
    with urllib.request.urlopen(request, timeout=120) as response:
        path.write_bytes(response.read())
    table = pl.read_csv(path, infer_schema=False)
    # The column with the place: "Total" is the US with Alaska, Hawaii and Puerto Rico.
    names = ("FIPS", "StateAbbreviation", "AreaOfInterest")
    place = next(name for name in names if name in table.columns)
    levels = ["None", "D0", "D1", "D2", "D3", "D4"]
    tables.append(
        table.select(
            pl.col(place).alias("place"),
            pl.col("MapDate").str.to_date("%Y%m%d").alias("map_date"),
            *(
                pl.col(old).str.replace_all(",", "").cast(pl.Float64).alias(new)
                for old, new in zip(levels, COLUMNS)
            ),
        )
    )

# 2. Prepare ----

data = pl.concat(tables)
{prepare}print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)

urls <- c(
{urls}
)
# The levels, from no dryness to exceptional drought (D4).
columns <- c({columns})

# 1. Fetch, keeping each raw answer ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

fetch <- function(number) {{
  path <- sprintf("data/raw/drought_%d.csv", number)
  request(urls[number]) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  table <- read.csv(path, colClasses = "character", check.names = FALSE)
  # The column with the place: "Total" is the US with Alaska, Hawaii and Puerto Rico.
  place <- intersect(c("FIPS", "StateAbbreviation", "AreaOfInterest"), names(table))[1]
  values <- table[c("None", "D0", "D1", "D2", "D3", "D4")]
  values[] <- lapply(values, function(x) as.numeric(gsub(",", "", x)))
  names(values) <- columns
  bind_cols(
    tibble(place = table[[place]], map_date = as.Date(table$MapDate, "%Y%m%d")),
    values
  )
}}

# 2. Prepare ----

data <- bind_rows(lapply(seq_along(urls), fetch))
{prepare}print(data)
"""

SEVERITY = ("d1_or_worse", "d2_or_worse", "d3_or_worse", "d4", "d0_or_worse")

PYTHON_YEARS = """\
# Of each year, the week with the largest part in drought.
SEVERITY = {severity}
data = (
    data.sort([*SEVERITY, "map_date"], descending=[True] * 5 + [False])
    .with_columns(year=pl.col("map_date").dt.year())
    .unique(["place", "year"], keep="first", maintain_order=True)
    .drop("year")
)
"""
R_YEARS = """\
# Of each year, the week with the largest part in drought.
data <- data |>
  arrange({severity}, map_date) |>
  distinct(place, year = format(map_date, "%Y"), .keep_all = TRUE) |>
  select(-year)
"""
PYTHON_ROUND = "data = data.with_columns(pl.col(COLUMNS).round(0))\n"
R_ROUND = "data <- mutate(data, across(all_of(columns), round))\n"
PYTHON_SORT = 'data = data.sort(["place", "map_date"], descending=[False, True])\n'
R_SORT = "data <- arrange(data, place, desc(map_date))\n"

PYTHON_RANK = """\
# Of places with the same share, the one with more of the worse levels goes first.
ORDER = {order}
data = (
    data.filter(pl.col("map_date") == pl.col("map_date").max())
    .sort([*ORDER, "place"], descending=[{descending}] * {size} + [False])
    .with_columns(rank=pl.col(ORDER[0]).rank("min", descending={descending}))
    .head({limit})
)
"""
R_RANK = """\
# Of places with the same share, the one with more of the worse levels goes first.
data <- data |>
  filter(map_date == max(map_date)) |>
  arrange({order}, place) |>
  mutate(rank = min_rank({first})) |>
  head({limit})
"""


def _write(
    tool: str,
    about: str,
    urls: list[str],
    counting: Counting,
    prepare: tuple[str, str],
    notes: list[str],
) -> ReproductionCode:
    header = (
        f"# {about}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: U.S. Drought Monitor, web service of the NDMC (no key)\n"
        f"# Terms: {constants.PERMISSION}\n"
        "# Output: `data`, and the raw answers in data/raw/\n"
    )
    names = constants.columns(counting)
    return ReproductionCode(
        tool=tool,
        source_url=constants.API,
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(
                    header=header,
                    urls=json.dumps(urls, indent=4),
                    columns=json.dumps(names),
                    prepare=prepare[0],
                ),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=R.format(
                    header=header,
                    urls=",\n".join(f"  {json.dumps(url)}" for url in urls),
                    columns=", ".join(map(json.dumps, names)),
                    prepare=prepare[1],
                ),
                packages=["dplyr", "httr2"],
            ),
        ],
        notes=[
            *notes,
            (
                "d1_or_worse is the part in drought. D0 is dry, not in drought. Levels "
                '"or worse" overlap: never add them up.'
            ),
            f"Credit the authors in these words: {constants.NOTICE}",
        ],
    )


def _find(name: str) -> places.Place:
    if found := places.area(name):
        return found
    if places.is_fips(name):
        return places.county(name.strip())
    raise InvalidInput(
        f"For a script, give a state, US, 'lower 48' or a county's FIPS code instead of "
        f"{name!r}. usdm_get_drought gives the code in place_id."
    )


@validate_call(config=ConfigDict(extra="forbid"))
def drought_scripts(
    places: list[str] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    frequency: Frequency = "week",
    measure: Measure = "area_percent",
    counting: Counting = "or_worse",
) -> ReproductionCode:
    client.check_counting(frequency, counting)
    start, end = client.check_dates(start_date, end_date)
    names = places or ["US", "CONUS"]
    if len(names) > constants.MAX_PLACES:
        raise InvalidInput(f"Give 1 to {constants.MAX_PLACES} places.")
    chosen = {place.place_id: place for place in map(_find, names)}
    python = r = ""
    notes = [f"Units: {MEASURES[measure][1].lower()}."]
    if frequency == "year":
        python += PYTHON_YEARS.format(severity=json.dumps(SEVERITY))
        r += R_YEARS.format(severity=", ".join(f"desc({name})" for name in SEVERITY))
        notes.append(client.BY_YEAR)
    if measure == "people":
        python, r = python + PYTHON_ROUND, r + R_ROUND
    if measure != "area_percent":
        notes.append(client.PEOPLE)
    return _write(
        "usdm_get_drought",
        f"Drought by level, maps from {start} to {end}",
        client.requests(list(chosen.values()), measure, counting, start, end),
        counting,
        (python + PYTHON_SORT, r + R_SORT),
        notes,
    )


@validate_call(config=ConfigDict(extra="forbid"))
def ranking_scripts(
    level: Literal["state", "county"] = "state",
    state: str | None = None,
    at_least: Level = "D1",
    date: date | None = None,
    order: Order = "highest",
    limit: int = 10,
) -> ReproductionCode:
    url = client.ranking_url(level, state, limit, date)
    column = constants.columns("or_worse")[1 + list(LEVELS).index(at_least)]
    by = list(dict.fromkeys([column, *SEVERITY]))
    highest = order == "highest"
    in_r = [f"desc({name})" if highest else name for name in by]
    return _write(
        "usdm_rank_places",
        f"Places by drought ({at_least} or worse)",
        [url],
        "or_worse",
        (
            PYTHON_RANK.format(
                order=json.dumps(by), descending=highest, size=len(by), limit=limit
            ),
            R_RANK.format(order=", ".join(in_r), first=in_r[0], limit=limit),
        ),
        [f"Units: {MEASURES['area_percent'][1].lower()}."],
    )
