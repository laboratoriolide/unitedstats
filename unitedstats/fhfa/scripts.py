"""Python and R scripts for the FHFA tools.

Every text that reaches the code is written as a quoted string that both languages
read the same way, after a check on its characters.
"""

import json
import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import ConfigDict, validate_call

from unitedstats.archive.pins import Pins
from unitedstats.core.errors import InvalidInput
from unitedstats.fhfa import constants
from unitedstats.fhfa.client import (
    COMPUTED,
    RankBy,
    check_range,
    resolve_places,
    resolve_quarter,
    uses_adjusted,
)
from unitedstats.fhfa.constants import (
    LEVELS,
    STEPS_PER_YEAR,
    Frequency,
    IndexName,
    Level,
)
from unitedstats.reproduce.schemas import ReproductionCode, Script

# Pins is a class of our own, so a caller cannot send one.
STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
# Letters and the punctuation of place names, such as "Coeur d'Alene, ID". The code
# writes them between double quotes, so none of these can end the text.
PLACE = re.compile(r"[\w .,()/&'-]{1,100}")

PYTHON = """\
{header}
# 0. Setup ----

import urllib.request
from pathlib import Path

import polars as pl

URL = "{url}"

# 1. Fetch, keeping the file as published ----

path = Path("data/raw/hpi_master.csv")
path.parent.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(URL, headers={{"User-Agent": "unitedstats-script"}})
with urllib.request.urlopen(request, timeout=300) as response:
    path.write_bytes(response.read())

# 2. Prepare ----


def with_change(data, name, steps):
    # By date, not by row: some metros miss quarters in their early years.
    before = data.select("place_id", pl.col("time") + steps, before="value")
    percent = ((pl.col("value") / pl.col("before") - 1) * 100).round(2)
    joined = data.join(before, on=["place_id", "time"], how="left")
    return joined.with_columns(percent.alias(name)).drop("before")


# The file also has distress-free and nonmetropolitan versions of some indexes.
main = (pl.col("hpi_type") == "traditional") | (pl.col("level") == "Puerto Rico")
data = (
    pl.read_csv(path, infer_schema_length=0)
    .filter(
        main,
        pl.col("hpi_flavor") == "{index}",
        pl.col("frequency") == "{frequency}",
    )
    .select(
        "place_id",
        "place_name",
        "level",
        pl.format("{{}}-{period_python}", "yr", {number_python}).alias("period"),
        (pl.col("yr").cast(pl.Int64) * {per_year} + pl.col("period").cast(pl.Int64))
        .alias("time"),
        pl.col("{column}").cast(pl.Float64, strict=False).alias("value"),
    )
)
for name, steps in {changes}:
    data = with_change(data, name, steps)
data = data.drop("time").drop_nulls("value").sort("place_id", "period")
{end}print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)

url <- "{url}"

# 1. Fetch, keeping the file as published ----

path <- "data/raw/hpi_master.csv"
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_perform(path = path)

# 2. Prepare ----

# By date, not by row: some metros miss quarters in their early years.
percent_change <- function(value, time, steps) {{
  round((value / value[match(time - steps, time)] - 1) * 100, 2)
}}

# The file also has distress-free and nonmetropolitan versions of some indexes.
data <- read.csv(path, colClasses = "character", encoding = "UTF-8") |>
  filter(
    hpi_type == "traditional" | level == "Puerto Rico",
    hpi_flavor == "{index}",
    frequency == "{frequency}"
  ) |>
  transmute(
    place_id,
    place_name,
    level,
    time = as.integer(yr) * {per_year} + as.integer(period),
    period = sprintf("%s-{period_r}", yr, as.integer(period)),
    value = suppressWarnings(as.numeric({column}))
  ) |>
  arrange(place_id, period) |>
  mutate(
{changes}
    .by = place_id
  ) |>
  filter(!is.na(value)) |>
  select(-time)
{end}print(data)
"""

GET_PYTHON = """\
places = {places}
start, end = {start}, {end}


def rows_of(place):
    names = pl.col("place_name").str.to_lowercase()
    same = data.filter((pl.col("place_id").str.to_lowercase() == place) | (names == place))
    # "denver" is the metro whose name starts with it.
    starts = pl.any_horizontal(names.str.starts_with(place + end) for end in "-, ")
    return same if same.height else data.filter(starts)


data = pl.concat(rows_of(place) for place in places).unique(maintain_order=True)
# A year alone stands for all of it.
if start:
    data = data.filter(pl.col("period") >= start)
if end:
    data = data.filter(pl.col("period").str.slice(0, len(end)) <= end)
{newest}data = data.sort(["place_id", "period"], descending=[False, True])
"""
GET_R = """\
places <- c({places})
start <- {start}
end <- {end}
rows_of <- function(place) {{
  names <- tolower(data$place_name)
  same <- tolower(data$place_id) == place | names == place
  # "denver" is the metro whose name starts with it.
  starts <- substr(names, 1, nchar(place)) == place &
    substr(names, nchar(place) + 1, nchar(place) + 1) %in% c("-", ",", " ")
  if (any(same)) data[same, ] else data[starts, ]
}}
data <- distinct(bind_rows(lapply(places, rows_of)))
# A year alone stands for all of it.
if (!is.null(start)) data <- filter(data, period >= start)
if (!is.null(end)) data <- filter(data, substr(period, 1, nchar(end)) <= end)
{newest}data <- arrange(data, place_id, desc(period))
"""
RANK_PYTHON = """\
data = data.filter(pl.col("level") == "{level}", pl.col("place_id") != "USA")
period = {period} or data["period"].max()
data = (
    data.filter(pl.col("period") == period)
    .drop_nulls("{by}")
    .sort(["{by}", "place_name"], descending=[True, False])
    .with_row_index("rank", offset=1)
)
{cut}"""
RANK_R = """\
data <- filter(data, level == "{level}", place_id != "USA")
wanted <- {period}
if (is.null(wanted)) wanted <- max(data$period)
data <- data |>
  filter(period == wanted, !is.na({by})) |>
  arrange(desc({by}), place_name) |>
  mutate(rank = row_number(), .before = 1)
{cut}"""


def _scripts(
    tool: str,
    index: IndexName,
    frequency: Frequency,
    adjusted: bool,
    changes: dict[str, int],
    ends: tuple[str, str],
    pins: Pins | None,
) -> ReproductionCode:
    quarterly = frequency == "quarterly"
    url = pins.url("fhfa-hpi-master", "this index") if pins else constants.FILE
    shared = {
        "header": (
            f"# FHFA House Price Index, {index}, {frequency}, "
            f"{'' if adjusted else 'not '}seasonally adjusted\n"
            f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
            f"# Source: FHFA HPI®, {constants.PAGE}\n"
            f"# {constants.NOTICE}\n"
            "# Output: `data`, and the published file in data/raw/\n"
        ),
        "url": url,
        "index": index,
        "frequency": frequency,
        "per_year": STEPS_PER_YEAR[frequency],
        "column": "index_sa" if adjusted else "index_nsa",
    }
    python = PYTHON.format(
        **shared,
        period_python="Q{}" if quarterly else "{}",
        number_python='"period"' if quarterly else 'pl.col("period").str.zfill(2)',
        changes=json.dumps(list(changes.items())),
        end=ends[0],
    )
    r = R.format(
        **shared,
        period_r="Q%d" if quarterly else "%02d",
        changes="\n".join(
            f"    {name} = percent_change(value, time, {steps}),"
            for name, steps in changes.items()
        ),
        end=ends[1],
    )
    result = ReproductionCode(
        tool=tool,
        source_url=url,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2"]),
        ],
        notes=[
            "Units: an index with a base period of 100, not a price. Changes in percent.",
            *([] if adjusted else ["The figures are not seasonally adjusted."]),
            COMPUTED,
            constants.NOTICE,
        ],
    )
    return pins.fix(result) if pins else result


@validate_call(config=STRICT)
def prices_scripts(
    places: list[str],
    index: IndexName = "purchase-only",
    frequency: Frequency = "quarterly",
    seasonally_adjusted: bool = True,
    start: str | None = None,
    end: str | None = None,
    pins: Pins | None = None,
) -> ReproductionCode:
    names = [p.lower() for p in resolve_places(places)]
    for name in names:
        if not PLACE.fullmatch(name):
            raise InvalidInput(f"Not a place name or code: {name!r}.")
    if frequency == "monthly" and index != "purchase-only":
        raise InvalidInput("Only the purchase-only index is monthly.")
    start, end = check_range(start, end, frequency)
    count = 0 if start or end else STEPS_PER_YEAR[frequency] + 1
    quoted = ", ".join(json.dumps(n, ensure_ascii=False) for n in names)
    return _scripts(
        "fhfa_get_house_prices",
        index,
        frequency,
        uses_adjusted(index, seasonally_adjusted),
        {"change_previous": 1, "change_year": STEPS_PER_YEAR[frequency]},
        (
            GET_PYTHON.format(
                places=f"[{quoted}]",
                start=json.dumps(start) if start else "None",
                end=json.dumps(end) if end else "None",
                newest=(
                    f'data = data.group_by("place_id", maintain_order=True).tail({count})\n'
                    if count
                    else ""
                ),
            ),
            GET_R.format(
                places=quoted,
                start=json.dumps(start) if start else "NULL",
                end=json.dumps(end) if end else "NULL",
                newest=(
                    f"data <- slice_tail(data, n = {count}, by = place_id)\n"
                    if count
                    else ""
                ),
            ),
        ),
        pins,
    )


@validate_call(config=STRICT)
def ranking_scripts(
    level: Level = "state",
    index: IndexName = "purchase-only",
    period: str | None = None,
    rank_by: RankBy = "year",
    order: Literal["highest", "lowest"] = "highest",
    limit: int = 10,
    seasonally_adjusted: bool = True,
    pins: Pins | None = None,
) -> ReproductionCode:
    period = resolve_quarter(period)
    if not 1 <= limit <= constants.MAX_RANKED:
        raise InvalidInput(f"limit goes from 1 to {constants.MAX_RANKED}.")
    values = {"level": LEVELS[level], "by": f"change_{rank_by}"}
    lowest = order == "lowest"
    return _scripts(
        "fhfa_rank_house_prices",
        index,
        "quarterly",
        uses_adjusted(index, seasonally_adjusted),
        {"change_quarter": 1, "change_year": 4, "change_five_years": 20},
        (
            RANK_PYTHON.format(
                **values,
                period=json.dumps(period) if period else "None",
                cut=f"data = data{'.reverse()' if lowest else ''}.head({limit})\n",
            ),
            RANK_R.format(
                **values,
                period=json.dumps(period) if period else "NULL",
                cut=(
                    ("data <- arrange(data, desc(rank))\n" if lowest else "")
                    + f"data <- slice_head(data, n = {limit})\n"
                ),
            ),
        ),
        pins,
    )
