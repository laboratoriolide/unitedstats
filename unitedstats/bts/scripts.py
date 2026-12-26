"""Python and R scripts for bts_get_transport.

Every name, column and date in them comes from the constants or passed the tool's checks.
"""

from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.bts import constants
from unitedstats.bts.client import address
from unitedstats.bts.constants import MISPLACED, SERIES, Name
from unitedstats.bts.transport import Request, resolve
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

HEADER = """\
# {title}
# Written by UnitedStats (bts_get_transport) on {today}
# Source: Bureau of Transportation Statistics (no key), with data from
# {agencies}
# {pages}
# Output: `data`, and the raw replies in data/raw/
"""

PYTHON = """\
{header}
# 0. Setup ----

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import polars as pl

URLS = {{
{urls}
}}

# 1. Fetch, keeping the raw replies ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
tables = {{}}
for name, url in URLS.items():
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    # BTS sometimes returns temporary server errors, so try up to three times.
    for wait in (2, 4, None):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                raw = response.read()
            break
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or wait is None:
                raise
            time.sleep(wait)
    (raw_dir / f"{{name}}.json").write_bytes(raw)
    tables[name] = pl.DataFrame(json.loads(raw), infer_schema_length=None)

# 2. Prepare each series ----

frames = []
{blocks}
data = pl.concat(frames)
print(data)
"""

BLOCK_PYTHON = """
# {title} ({units})
values = (
    tables["{code}"]
    .select(
        series=pl.lit("{name}"),
        period=pl.col("{date}").str.head(7),
        value=({value}).round({decimals}),
    )
{fix}    .unique()
    .sort("period")
)
{quarters}# Keep the gaps between the first figure and the newest, and drop the empty ends.
known = values.drop_nulls("value")["period"]
values = values.filter(
    (pl.col("period") >= known.min()) & (pl.col("period") <= known.max())
)
{years}{window}{labels}frames.append(values)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

urls <- c(
{urls}
)

# 1. Fetch, keeping the raw replies ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
download <- function(name) {{
  path <- file.path("data/raw", paste0(name, ".json"))
  request(urls[[name]]) |>
    req_user_agent("unitedstats-script") |>
    # BTS sometimes returns temporary server errors, so try up to three times.
    req_retry(max_tries = 3, is_transient = function(resp) {{
      resp_status(resp) %in% c(429, 500, 502, 503, 504)
    }}) |>
    req_perform(path = path)
  as_tibble(fromJSON(path))
}}
tables <- lapply(setNames(nm = names(urls)), download)

# 2. Prepare each series ----

frames <- list()
{blocks}
data <- bind_rows(frames)
print(data)
"""

BLOCK_R = """
# {title} ({units})
values <- tables[["{code}"]] |>
  transmute(
    series = "{name}",
    period = substr({date}, 1, 7),
    value = round({value}, {decimals})
  ) |>
{fix}  distinct() |>
  arrange(period)
{quarters}# Keep the gaps between the first figure and the newest, and drop the empty ends.
known <- values$period[!is.na(values$value)]
values <- filter(values, period >= min(known), period <= max(known))
{years}{window}{labels}frames[["{name}"]] <- values
"""

FIX = "# BTS lists April 2023 twice. The other value, 9,055, is that of 2025-Q2."


def _python(name: Name, request: Request) -> str:
    series = SERIES[name]
    fields = series.fields if series.always_adjusted else request.fields(series)
    value = " + ".join(f'pl.col("{f}").cast(pl.Float64)' for f in fields)
    fix = quarters = years = window = labels = ""
    if name == "traffic_deaths":
        right = constants.RIGHT_VALUES[fields[0], "2023-04"]
        fix = (
            f'    {FIX}\n    .filter((pl.col("period") != "2023-04") | '
            f'(pl.col("value") == {right:.0f}))\n'
        )
    if series.quarterly:
        quarters = (
            "# A quarter's figure is in the row of its first month.\n"
            "values = values.filter(\n"
            '    pl.col("period").str.slice(5, 2).is_in(["01", "04", "07", "10"])\n)\n'
        )
        labels = (
            "values = values.with_columns(\n    period=pl.format(\n"
            '        "{}-Q{}",\n        pl.col("period").str.head(4),\n'
            '        (pl.col("period").str.slice(5, 2).cast(pl.Int64) + 2) // 3,\n'
            "    )\n)\n"
        )
    if request.yearly:
        labels = ""
        years = (
            "# Whole years only. A year with a missing part has no total.\n"
            "values = (\n"
            '    values.group_by("series", period=pl.col("period").str.head(4))\n'
            '    .agg(pl.len().alias("parts"), pl.col("value").null_count().alias("gaps"), '
            '"value")\n'
            f'    .filter(pl.col("parts") == {4 if series.quarterly else 12})\n'
            "    .select(\n"
            '        "series",\n'
            '        "period",\n'
            '        value=pl.when(pl.col("gaps") == 0).then(pl.col("value").list.sum()),\n'
            "    )\n"
            '    .sort("period")\n'
            ")\n"
        )
    first, last = _ends(request)
    if first:
        window += f'values = values.filter(pl.col("period") >= "{first}")\n'
    if last:
        window += f'values = values.filter(pl.col("period") <= "{last}")\n'
    if count := request.newest(series):
        window = f"values = values.tail({count})\n"
    if series.scale != 1:
        value = (
            f"({value}) * {series.scale:.0f}"
            if "+" in value
            else (f"{value} * {series.scale:.0f}")
        )
    return BLOCK_PYTHON.format(
        title=series.title, units=series.units, code=_file(name), name=name,
        date=series.dataset.date, value=value, decimals=series.decimals, fix=fix,
        quarters=quarters, years=years, window=window, labels=labels,
    )  # fmt: skip


def _r(name: Name, request: Request) -> str:
    series = SERIES[name]
    fields = series.fields if series.always_adjusted else request.fields(series)
    value = " + ".join(f"as.numeric({f})" for f in fields)
    fix = quarters = years = window = labels = ""
    if name == "traffic_deaths":
        right = constants.RIGHT_VALUES[fields[0], "2023-04"]
        fix = f'  {FIX}\n  filter(period != "2023-04" | value == {right:.0f}) |>\n'
    if series.quarterly:
        quarters = (
            "# A quarter's figure is in the row of its first month.\n"
            'values <- filter(values, substr(period, 6, 7) %in% c("01", "04", "07", '
            '"10"))\n'
        )
        labels = (
            "values <- mutate(\n  values,\n  period = paste0(\n"
            '    substr(period, 1, 4), "-Q",\n'
            "    (as.integer(substr(period, 6, 7)) + 2) %/% 3\n  )\n)\n"
        )
    if request.yearly:
        labels = ""
        years = (
            "# Whole years only. A year with a missing part has no total.\n"
            "values <- values |>\n"
            "  mutate(period = substr(period, 1, 4)) |>\n"
            "  summarise(value = sum(value), parts = n(), .by = c(series, period)) |>\n"
            f"  filter(parts == {4 if series.quarterly else 12}) |>\n"
            "  select(-parts)\n"
        )
    first, last = _ends(request)
    if first:
        window += f'values <- filter(values, period >= "{first}")\n'
    if last:
        window += f'values <- filter(values, period <= "{last}")\n'
    if count := request.newest(series):
        window = f"values <- slice_tail(values, n = {count})\n"
    if series.scale != 1:
        value = f"{value} * {series.scale:.0f}"
    return BLOCK_R.format(
        title=series.title, units=series.units, code=_file(name), name=name,
        date=series.dataset.date, value=value, decimals=series.decimals, fix=fix,
        quarters=quarters, years=years, window=window, labels=labels,
    )  # fmt: skip


def _file(name: Name) -> str:
    return SERIES[name].dataset.code.replace("-", "_")


def _ends(request: Request) -> tuple[str | None, str | None]:
    size = 4 if request.yearly else 7
    return request.start and request.start[:size], request.end and request.end[:size]


@validate_call(config=STRICT)
def transport_scripts(
    series: list[Name],
    start: str | None = None,
    end: str | None = None,
    seasonally_adjusted: bool = False,
    yearly: bool = False,
) -> ReproductionCode:
    request = resolve(series, start, end, seasonally_adjusted, yearly)
    chosen = [SERIES[name] for name in request.names]
    urls = {}
    for dataset in request.datasets:
        used = [
            field
            for s in chosen
            if s.dataset == dataset
            for field in (s.fields if s.always_adjusted else request.fields(s))
        ]
        urls[dataset.code.replace("-", "_")] = address(
            dataset, list(dict.fromkeys(used))
        )
    header = HEADER.format(
        title="US transport figures",
        today=f"{datetime.now(UTC):%Y-%m-%d}",
        agencies="; ".join(dict.fromkeys(s.agency for s in chosen)),
        pages=" and ".join(d.page for d in request.datasets),
    )
    adjusted = [
        n for n in request.names if request.adjusted or SERIES[n].always_adjusted
    ]
    units = "; ".join(
        f"{name}: {SERIES[name].units}, "
        + ("" if name in adjusted else "not ")
        + "seasonally adjusted"
        for name in request.names
    )
    notes = [f"Units. {units}.", *dict.fromkeys(n for s in chosen for n in s.notes)]
    if "traffic_deaths" in request.names:
        notes.append(MISPLACED)
    notes.append("A later run can return other figures: BTS adds months and revises.")
    return ReproductionCode(
        tool="bts_get_transport",
        source_url=next(iter(urls.values())),
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(
                    header=header,
                    urls="\n".join(f'    "{k}": "{u}",' for k, u in urls.items()),
                    blocks="".join(_python(name, request) for name in request.names),
                ),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=R.format(
                    header=header,
                    urls=",\n".join(f'  {k} = "{u}"' for k, u in urls.items()),
                    blocks="".join(_r(name, request) for name in request.names),
                ),
                packages=["dplyr", "httr2", "jsonlite"],
            ),
        ],
        notes=notes,
    )
