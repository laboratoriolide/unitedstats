"""Python and R scripts for the NOAA tools.

Every text that reaches the code comes from this module's own lists or is made of
digits, so nothing the caller writes is copied into a script.
"""

import json
from datetime import UTC, datetime
from typing import Any

from pydantic import ConfigDict, validate_call

from unitedstats.archive.pins import Pins
from unitedstats.census.constants import STATE_FIPS
from unitedstats.core.errors import InvalidInput
from unitedstats.noaa import client, constants, places
from unitedstats.noaa.client import COMPUTED, Months, Order, RankBy
from unitedstats.noaa.constants import MEASURES, STATES, Level, MeasureName, Span
from unitedstats.reproduce.schemas import ReproductionCode, Script

# Pins is a class of our own, so a caller cannot send one.
STRICT = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

PYTHON = """\
{header}
# 0. Setup ----

import urllib.request
from pathlib import Path

import polars as pl

URL = "{url}"
FILE = "{file}"
# Digits of a place's code: 3 in the state file, 5 in the county file.
WIDTHS = {widths}
CODES = {codes}


def download(name):
    request = urllib.request.Request(
        {python_address}, headers={{"User-Agent": "unitedstats-script"}}
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return response.read()


# 1. Fetch, keeping the files as published ----

folder = Path("data/raw")
folder.mkdir(parents=True, exist_ok=True)
date = {python_date}
rows = []
for kind, width in WIDTHS.items():
    path = folder / f"climdiv-{{FILE}}{{kind}}-v1.0.0-{{date}}"
    path.write_bytes(download(path.name))
    # After the place come the element and the year, then twelve months.
    start = 6 if width == 3 else 7
    with open(path, encoding="ascii") as lines:
        for line in lines:
            if {keep}:
                values = line[start + 4 :].replace(".", "").split()
                rows += [
                    (line[:width], int(line[start : start + 4]), month, int(value))
                    for month, value in enumerate(values, start=1)
                ]

# 2. Prepare ----

# Hundredths, as whole numbers, so that sums and ranks are exact.
data = pl.DataFrame(
    rows, schema=["code", "year", "month", "hundredths"], orient="row"
).filter(pl.col("hundredths") > {missing})
newest = data.filter(pl.col("code") == pl.col("code").first()).row(-1)[2]
months = {months}
back = {back}
data = (
    data.filter(pl.col("month").is_in(months))
    # Winter takes the year it ends in.
    .with_columns(
        year=pl.col("year") + pl.when(pl.col("month") == 12).then(back).otherwise(0),
        group={group},
        # NOAA gives the nation to hundredths and the other temperatures to tenths.
        step={step},
    )
    .group_by("code", "group", "year", "step")
    .agg(pl.col("hundredths").sum(), n=pl.len())
    .filter(pl.col("n") == {complete})
    .with_columns(
        value=(pl.col("hundredths") / ({divide} * pl.col("step")) + 0.5).floor()
        * pl.col("step")
    )
)

# 3. Compare with the normal and with every other year ----

state = pl.when(pl.col("code").str.len_chars() == 5)
state = state.then(pl.col("code").str.slice(0, 2)).otherwise(
    pl.col("code").str.slice(1)
)
first = pl.when(state == "50").then(1925).when(state == "49").then(1991)
last = pl.when(state == "49").then(2020).otherwise(2000)
normals = (
    data.filter(pl.col("year").is_between(first.otherwise(1901), last))
    .group_by("code", "group")
    .agg(
        normal=(pl.col("value").sum() / (pl.len() * pl.col("step").first()) + 0.5)
        .floor()
        * pl.col("step").first()
    )
)
place = ["code", "group"]
data = data.join(normals, on=place).select(
    "code",
    "group",
    "year",
    value=pl.col("value") / 100,
    normal=pl.col("normal") / 100,
    departure=(pl.col("value") - pl.col("normal")) / 100,
{percent_python}    rank_highest=pl.col("value").rank("min", descending=True).over(place),
    rank_lowest=pl.col("value").rank("min").over(place),
    years_ranked=pl.len().over(place),
)
{end}print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)

url <- "{url}"
file <- "{file}"
# Digits of a place's code: 3 in the state file, 5 in the county file.
widths <- {widths_r}
codes <- {codes_r}

download <- function(name, path = NULL) {{
  request({r_address}) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
}}

# 1. Fetch, keeping the files as published ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
date <- {r_date}
read_months <- function(kind) {{
  name <- sprintf("climdiv-%s%s-v1.0.0-%s", file, kind, date)
  path <- file.path("data/raw", name)
  download(name, path)
  width <- widths[[kind]]
  # After the place come the element and the year, then twelve months.
  start <- if (width == 3) 7 else 8
  lines <- readLines(path)
  lines <- lines[{keep_r}]
  lapply(1:12, function(month) {{
    from <- start + 4 + 7 * (month - 1)
    tibble(
      code = substr(lines, 1, width),
      year = as.integer(substr(lines, start, start + 3)),
      month = month,
      # Hundredths, as whole numbers, so that sums and ranks are exact.
      hundredths = round(100 * as.numeric(substr(lines, from, from + 6)))
    )
  }}) |>
    bind_rows()
}}

# 2. Prepare ----

data <- bind_rows(lapply(names(widths), read_months)) |>
  filter(hundredths > {missing})
newest <- data |>
  filter(code == first(code)) |>
  slice_max(year * 12 + month, n = 1) |>
  pull(month)
months <- {months_r}
back <- {back}
data <- data |>
  filter(month %in% months) |>
  mutate(
    # Winter takes the year it ends in.
    year = year + if_else(month == 12, back, 0),
    group = {group_r},
    # NOAA gives the nation to hundredths and the other temperatures to tenths.
    step = {step_r}
  ) |>
  summarise(
    hundredths = sum(hundredths),
    n = n(),
    .by = c(code, group, year, step)
  ) |>
  filter(n == {complete_r}) |>
  mutate(value = floor(hundredths / ({divide} * step) + 0.5) * step)

# 3. Compare with the normal and with every other year ----

data <- data |>
  mutate(
    state = if_else(nchar(code) == 5, substr(code, 1, 2), substr(code, 2, 3)),
    first = case_when(state == "50" ~ 1925, state == "49" ~ 1991, .default = 1901),
    last = if_else(state == "49", 2020, 2000)
  ) |>
  mutate(
    normal = floor(
      sum(value[year >= first & year <= last]) /
        (sum(year >= first & year <= last) * step) + 0.5
    ) * step,
    rank_highest = min_rank(desc(value)),
    rank_lowest = min_rank(value),
    years_ranked = n(),
    .by = c(code, group)
  ) |>
  transmute(
    code,
    group,
    year,
    departure = (value - normal) / 100,
{percent_r}    value = value / 100,
    normal = normal / 100,
    rank_highest,
    rank_lowest,
    years_ranked
  )
{end_r}print(data)
"""

GET_PYTHON = """\
ids = {ids}
data = data.with_columns(
    place_id=pl.col("code").replace_strict(ids, return_dtype=pl.String),
    period={period},
).drop("code", "group")
{years}data = data.sort(["place_id", "period"], descending=[False, True])
"""
GET_R = """\
ids <- {ids}
data <- data |>
  mutate(place_id = unname(ids[code]), period = {period}) |>
  select(-code, -group)
{years}data <- arrange(data, place_id, desc(period))
"""
RANK_PYTHON = """\
{ids}year = {year} or data["year"].max()
data = (
    data.filter(pl.col("year") == year)
    .drop_nulls("{by}")
    .with_columns(rank=pl.col("{by}").rank("min", descending={descending}))
    .sort("rank", "place_id")
    .drop("code", "group")
    .head({limit})
)
"""
RANK_R = """\
{ids}wanted <- {year}
data <- data |>
  filter(year == wanted, !is.na({column})) |>
  mutate(rank = min_rank({by})) |>
  arrange(rank, place_id) |>
  select(-code, -group) |>
  slice_head(n = {limit})
"""


def _vector(values: list[str]) -> str:
    return f"c({', '.join(json.dumps(v) for v in values)})"


def _wrapped(values: list[str], indent: str = "    ") -> str:
    """Quoted, comma-separated and broken into lines."""
    lines = [
        indent + ", ".join(json.dumps(v) for v in values[i : i + 10])
        for i in range(0, len(values), 10)
    ]
    return ",\n".join(lines)


def _access(
    measure: MeasureName, kinds: dict[str, int], pins: Pins | None
) -> dict[str, str]:
    """The parts of the scripts that depend on where the files are."""
    if pins is None:
        return {
            "url": constants.FILES,
            "python_address": 'f"{URL}/{name}"',
            "python_date": 'download("procdate.txt").decode().strip()',
            "r_address": 'paste0(url, "/", name)',
            "r_date": 'trimws(rawToChar(resp_body_raw(download("procdate.txt"))))',
        }
    if "cy" in kinds:
        raise InvalidInput("No dated copies are kept of NOAA's county figures.")
    name = measure.replace("_", " ")
    copy = pins.url(f"noaa-state-{measure.replace('_', '-')}", f"NOAA's {name}")
    date = f'"copy-{copy.rsplit("-", 1)[1].partition("T")[0]}"'
    return {
        "url": copy,
        "python_address": "URL",
        "python_date": date,
        "r_address": "url",
        "r_date": date,
    }


def _scripts(
    tool: str,
    measure: MeasureName,
    span: Span,
    month: int | None,
    kinds: dict[str, int],
    codes: list[str] | str,
    ends: tuple[str, str],
    pins: Pins | None,
    extra_notes: tuple[str, ...] = (),
) -> ReproductionCode:
    """`codes` is a list of places, or the start of the codes of a whole group."""
    every_month = span == "month" and month is None and tool == "noaa_get_climate"
    if every_month:
        python_months, r_months = "list(range(1, 13))", "1:12"
    elif span == "month":
        python_months, r_months = (f"[{month or 'newest'}]", str(month or "newest"))
    elif span == "year_to_date":
        python_months = f"list(range(1, {month or 'newest'} + 1))"
        r_months = f"1:{month or 'newest'}"
    else:
        spelled: Months = client.span_months(span, 1)
        numbers = ", ".join(str(m) for _, m in spelled)
        python_months, r_months = f"[{numbers}]", f"c({numbers})"
    rain = measure == "precipitation"
    whole = isinstance(codes, str)
    shared: dict[str, Any] = {
        "header": (
            f"# NOAA climate, {measure.replace('_', ' ')}, "
            f"{span.replace('_', ' ')}, in {MEASURES[measure].units}\n"
            f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
            "# Source: NOAA National Centers for Environmental Information, NClimDiv, "
            "doi:10.7289/V5M32STR\n"
            "# Output: `data`, and the published files in data/raw/\n"
        ),
        **_access(measure, kinds, pins),
        "file": MEASURES[measure].file,
        "missing": -999 if rain else -9990,
        "back": 1 if span == "winter" else 0,
        # Precipitation adds up; temperature is averaged.
        "divide": 1 if rain else 'pl.col("n")',
    }
    python = PYTHON.format(
        **shared,
        widths=json.dumps(kinds),
        codes=json.dumps(codes),
        keep="line.startswith(CODES)"
        + (' and line[:width] <= "050"' if whole and "st" in kinds else "")
        if whole
        else "line[:width] in CODES",
        months=python_months,
        group='pl.col("month")' if every_month else "pl.lit(0)",
        step="pl.lit(1)"
        if rain
        else 'pl.when(pl.col("code") == "110").then(1).otherwise(10)',
        complete="1" if every_month else "len(months)",
        percent_python=(
            '    percent_of_normal=pl.when(pl.col("normal") > 0).then(\n'
            '        (pl.col("value") * 1000 / pl.col("normal") + 0.5).floor() / 10\n'
            "    ),\n"
            if rain
            else ""
        ),
        end=ends[0],
    )
    r = R.format(
        **shared | {"divide": 1 if rain else "n"},
        widths_r="c(" + ", ".join(f"{k} = {w}" for k, w in kinds.items()) + ")",
        codes_r=json.dumps(codes) if isinstance(codes, str) else _vector(codes),
        keep_r=(
            "startsWith(lines, codes)"
            + (' & substr(lines, 1, 3) <= "050"' if "st" in kinds else "")
            if whole
            else "substr(lines, 1, width) %in% codes"
        ),
        months_r=r_months,
        group_r="month" if every_month else "0",
        step_r="1" if rain else 'if_else(code == "110", 1, 10)',
        complete_r="1" if every_month else "length(months)",
        percent_r=(
            "    percent_of_normal = if_else(\n"
            "      normal > 0, floor(value * 1000 / normal + 0.5) / 10, NA\n"
            "    ),\n"
            if rain
            else ""
        ),
        end_r=ends[1],
    )
    result = ReproductionCode(
        tool=tool,
        source_url=constants.DATE_FILE,
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2"]),
        ],
        notes=[f"Units: {MEASURES[measure].units}.", COMPUTED, *extra_notes],
    )
    return pins.fix(result) if pins else result


@validate_call(config=STRICT)
def climate_scripts(
    places: list[str],
    measure: MeasureName = "average_temperature",
    span: Span = "month",
    month: int | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    pins: Pins | None = None,
) -> ReproductionCode:
    client.check_span(span, month)
    client.check_years(start_year, end_year)
    ids = {}
    for name in client.clean_places(places):
        code, place_id = _place(name)
        ids[code] = place_id
    kinds = {
        kind: width
        for kind, width in (("st", 3), ("cy", 5))
        if any(len(code) == width for code in ids)
    }
    every_month = span == "month" and month is None
    python_years = r_years = ""
    if start_year:
        python_years += f'data = data.filter(pl.col("year") >= {start_year})\n'
        r_years += f"data <- filter(data, year >= {start_year})\n"
    if end_year:
        python_years += f'data = data.filter(pl.col("year") <= {end_year})\n'
        r_years += f"data <- filter(data, year <= {end_year})\n"
    if not python_years:
        count = 13 if every_month else 10
        python_years = (
            'data = data.sort("period").group_by("place_id", maintain_order=True)'
            f".tail({count})\n"
        )
        r_years = f"data <- slice_max(data, period, n = {count}, by = place_id)\n"
    period_month = 'pl.col("group")' if every_month else "pl.lit(months[0])"
    return _scripts(
        "noaa_get_climate",
        measure,
        span,
        month,
        kinds,
        list(ids),
        (
            GET_PYTHON.format(
                ids=json.dumps(ids),
                period=(
                    f'pl.format("{{}}-{{}}", "year", {period_month}'
                    ".cast(pl.String).str.zfill(2))"
                    if span == "month"
                    else 'pl.col("year").cast(pl.String)'
                ),
                years=python_years,
            ),
            GET_R.format(
                ids="c("
                + ", ".join(
                    f"{json.dumps(k)} = {json.dumps(v)}" for k, v in ids.items()
                )
                + ")",
                period=(
                    f'sprintf("%d-%02d", as.integer(year), '
                    f"as.integer({'group' if every_month else 'months'}))"
                    if span == "month"
                    else "as.character(year)"
                ),
                years=r_years,
            ),
        ),
        pins,
        (
            client.RANKED_NORMALS,
            *([client.CONTIGUOUS] if constants.NATION in ids else []),
        ),
    )


def _place(name: str) -> tuple[str, str]:
    known = places.area(name)
    if known:
        return known.code, known.place_id
    if name.casefold() in places.DC_NAMES:
        return constants.DC_CODE, constants.DC_FIPS
    if places.is_fips(name):
        return places.county_code(name), name
    raise InvalidInput(
        f"For a county, pass its FIPS code instead of {name!r}: noaa_get_climate "
        "returns it as place_id."
    )


@validate_call(config=STRICT)
def ranking_scripts(
    level: Level = "state",
    state: str | None = None,
    measure: MeasureName = "average_temperature",
    span: Span = "month",
    month: int | None = None,
    year: int | None = None,
    rank_by: RankBy = "departure",
    order: Order = "highest",
    limit: int = 10,
    pins: Pins | None = None,
) -> ReproductionCode:
    inside = client.check_ranking(
        level, state, measure, span, month, year, rank_by, limit
    )
    if level == "state":
        ids = list(STATES)
        python_ids = (
            f"# In the order of NOAA's codes, 001 to 050.\nids = [\n{_wrapped(ids)},\n]\n"
            'names = {f"{n:03}": name for n, name in enumerate(ids, start=1)}\n'
            'data = data.with_columns(place_id=pl.col("code").replace_strict(names))\n'
        )
        r_ids = (
            f"# In the order of NOAA's codes, 001 to 050.\nids <- c(\n{_wrapped(ids, '  ')}"
            "\n)\ndata <- mutate(data, place_id = ids[as.integer(code)])\n"
        )
        codes = "0"
    else:
        ids = [STATE_FIPS[name] for name in STATES.values()]
        python_ids = (
            "# FIPS codes in the order of NOAA's state codes, 01 to 50.\n"
            f"ids = [\n{_wrapped(ids)},\n]\n"
            'names = {f"{n:02}": fips for n, fips in enumerate(ids, start=1)}\n'
            "# NOAA files the District of Columbia under Maryland.\n"
            "data = data.with_columns(\n"
            f'    place_id=pl.when(pl.col("code") == "{constants.DC_CODE}")\n'
            f'    .then(pl.lit("{constants.DC_FIPS}"))\n'
            "    .otherwise(\n"
            '        pl.col("code").str.slice(0, 2).replace_strict(names)\n'
            '        + pl.col("code").str.slice(2)\n'
            "    )\n)\n"
        )
        r_ids = (
            "# FIPS codes in the order of NOAA's state codes, 01 to 50.\n"
            f"ids <- c(\n{_wrapped(ids, '  ')}\n)\n"
            "# NOAA files the District of Columbia under Maryland.\n"
            "data <- mutate(data, place_id = if_else(\n"
            f'  code == "{constants.DC_CODE}", "{constants.DC_FIPS}",\n'
            "  paste0(ids[as.integer(substr(code, 1, 2))], substr(code, 3, 5))\n))\n"
        )
        codes = inside.code[1:] if inside else ""
        if inside:
            python_ids += (
                f'data = data.filter(pl.col("place_id") != "{constants.DC_FIPS}")\n'
            )
            r_ids += f'data <- filter(data, place_id != "{constants.DC_FIPS}")\n'
    highest = order == "highest"
    return _scripts(
        "noaa_rank_places",
        measure,
        span,
        month,
        {"st": 3} if level == "state" else {"cy": 5},
        codes,
        (
            RANK_PYTHON.format(
                ids=python_ids,
                year=year,
                by=rank_by,
                descending=highest,
                limit=limit,
            ),
            RANK_R.format(
                ids=r_ids,
                year=year or "max(data$year)",
                column=rank_by,
                by=f"desc({rank_by})" if highest else rank_by,
                limit=limit,
            ),
        ),
        pins,
        (
            client.RANKED_NORMALS,
            (
                "The script gives a state's letters or a county's FIPS code, not its "
                "name, and leaves out the line for the United States."
            ),
        ),
    )
