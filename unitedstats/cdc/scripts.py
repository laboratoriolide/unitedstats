"""Python and R scripts for the CDC tools.

Each script makes the tool's own request, whose address is written into it, and repeats
the tool's calculation. The text of the caller in it is limited to checked periods and
to names from fixed lists.
"""

from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.cdc import counts, rates, state_rates
from unitedstats.cdc.client import Request, Window, places
from unitedstats.cdc.constants import BirthTopic, Cause, FinalCause, Race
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
FIELDS = "{fields}".split()

# 1. Fetch, keeping the raw reply ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(URL, headers={{"User-Agent": "unitedstats-script"}})
with urllib.request.urlopen(request, timeout=120) as response:
    raw = response.read()
(raw_dir / "cdc.json").write_bytes(raw)

# 2. Prepare ----

# Every value arrives as text, and CDC leaves out the missing ones.
data = pl.DataFrame(json.loads(raw), schema=dict.fromkeys(FIELDS, pl.String))
{prepare}
{keep}
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

url <- "{url}"
fields <- strsplit("{fields}", " ")[[1]]

# 1. Fetch, keeping the raw reply ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_perform(path = "data/raw/cdc.json")

# 2. Prepare ----

# Every value arrives as text, and CDC leaves out the missing ones.
data <- as_tibble(fromJSON("data/raw/cdc.json"))
data[setdiff(fields, names(data))] <- NA_character_
{prepare}
{keep}
print(data)
"""

NEWER = "A later run can return other figures: CDC adds periods and revises some."


def _keep(
    chosen: Window, period: str, series: str, order: list[str]
) -> tuple[str, str]:
    """Code that keeps the periods the tool returns and sorts as it does.

    A name in `order` that starts with '-' sorts from high to low.
    """
    if chosen.start is None and chosen.end is None:
        python = (
            f"# The newest {chosen.newest} of each `{series}`.\n"
            f'rank = pl.col("{period}").rank("dense", descending=True)\n'
            f'data = data.filter(rank.over("{series}") <= {chosen.newest})\n'
        )
        r = (
            f"# The newest {chosen.newest} of each `{series}`.\n"
            f"data <- data |>\n"
            f"  filter(dense_rank(desc({period})) <= {chosen.newest}, .by = {series})\n"
        )
    else:
        python = r = ""
        for sign, bound in ((">=", chosen.start), ("<=", chosen.end)):
            if bound:
                python += f'data = data.filter(pl.col("{period}") {sign} "{bound}")\n'
                r += f'data <- filter(data, {period} {sign} "{bound}")\n'
    names = [f"-{period}", *order]
    columns = ", ".join(f'"{n.lstrip("-")}"' for n in names)
    down = ", ".join(str(n.startswith("-")) for n in names)
    python += f"data = data.sort([{columns}], descending=[{down}])"
    r_names = ", ".join(f"desc({n[1:]})" if n.startswith("-") else n for n in names)
    return python, r + f"data <- arrange(data, {r_names})"


def _code(
    tool: str,
    title: str,
    request: Request,
    prepare: tuple[str, str],
    keep: tuple[str, str],
    units: str,
    warnings: list[str],
    source: str = "CDC, National Center for Health Statistics",
) -> ReproductionCode:
    dataset = request.dataset
    header = (
        f"# {title}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: {source}, {dataset.title}\n"
        f"# {dataset.page}\n"
        "# Output: `data`, and the raw reply in data/raw/\n"
    )
    code = [
        template.format(
            header=header,
            url=request.url,
            fields=" ".join(request.fields),
            prepare=prepare[i].strip("\n"),
            keep=keep[i],
        )
        for i, template in enumerate((PYTHON, R))
    ]
    return ReproductionCode(
        tool=tool,
        source_url=request.url,
        scripts=[
            Script(language="python", code=code[0], packages=["polars"]),
            Script(language="r", code=code[1], packages=["dplyr", "httr2", "jsonlite"]),
        ],
        notes=[f"Units: {units}.", *warnings, NEWER],
    )


RATES = (
    """
data = data.select(
    month=pl.col("year_and_month").str.head(7),
    topic=pl.col("natality_topic"),
    indicator=pl.col("indicator"),
    race=pl.col("race_and_hispanic_origin"),
    rate=pl.col("rate").cast(pl.Float64),
    unit=pl.col("unit"),
    flag=pl.col("flag"),
)
""",
    """
data <- data |>
  transmute(
    month = substr(year_and_month, 1, 7),
    topic = natality_topic,
    indicator,
    race = race_and_hispanic_origin,
    rate = as.numeric(rate),
    unit,
    flag
  )
""",
)


def _rates(
    tool: str, title: str, resolved: tuple[Request, Window], warnings: list[str]
) -> ReproductionCode:
    request, chosen = resolved
    keep = _keep(chosen, "month", "indicator", ["topic", "indicator", "race"])
    units = "each row has its own in the column `unit`"
    return _code(tool, title, request, RATES, keep, units, warnings)


@validate_call(config=STRICT)
def birth_rate_scripts(
    topics: list[BirthTopic] | None = None,
    races: list[Race] | None = None,
    span: rates.Span = "12-month",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    return _rates(
        "cdc_get_birth_rates",
        "U.S. birth rates, provisional",
        rates.resolve_births(topics, races, span, start, end),
        rates.birth_warnings(span),
    )


@validate_call(config=STRICT)
def death_rate_scripts(
    causes: list[Cause] | None = None,
    races: list[Race] | None = None,
    span: rates.Span = "12-month",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    return _rates(
        "cdc_get_death_rates",
        "U.S. death rates, provisional",
        rates.resolve_deaths(causes, races, span, start, end),
        rates.death_warnings(causes, span),
    )


@validate_call(config=STRICT)
def infant_maternal_scripts(
    kind: rates.Kind = "infant",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    return _rates(
        "cdc_get_infant_maternal_mortality",
        f"U.S. {kind} mortality, provisional",
        rates.resolve_infant_maternal(kind, start, end),
        rates.infant_maternal_warnings(kind),
    )


COUNTS = (
    """
months = "January February March April May June July August September October November December"
number = {name: f"{i:02d}" for i, name in enumerate(months.split(), start=1)}
data = data.select(
    month=pl.col("year") + "-" + pl.col("month").replace_strict(number),
    state=pl.col("state"),
    count=pl.col("data_value").cast(pl.Float64).cast(pl.Int64),
)
""",
    """
data <- data |>
  transmute(
    month = sprintf("%s-%02d", year, match(month, month.name)),
    state,
    count = as.numeric(data_value)
  )
""",
)


@validate_call(config=STRICT)
def count_scripts(
    measure: counts.Measure = "births",
    states: list[str] | None = None,
    span: rates.Span = "1-month",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    request, chosen = counts.resolve_counts(measure, states, span, start, end)
    result = _code(
        "cdc_get_birth_death_counts",
        f"U.S. {measure}, provisional counts",
        request,
        COUNTS,
        _keep(chosen, "month", "state", ["state"]),
        measure,
        counts.count_warnings(measure, places(states, counts.COUNT_PLACES)),
    )
    result.notes.append("CDC writes the states in capitals.")
    return result


DEATHS_PY = """
data = data.select(
    period={period},
    state=pl.col("state"),
    through=pl.col("end_date").str.head(10),
    deaths=pl.col("total_deaths").cast(pl.Int64),
    covid_19=pl.col("covid_19_deaths").cast(pl.Int64),
    pneumonia=pl.col("pneumonia_deaths").cast(pl.Int64),
    influenza=pl.col("influenza_deaths").cast(pl.Int64),
)
"""
DEATHS_R = """
data <- data |>
  transmute(
    period = {period},
    state,
    through = substr(end_date, 1, 10),
    deaths = as.numeric(total_deaths),
    covid_19 = as.numeric(covid_19_deaths),
    pneumonia = as.numeric(pneumonia_deaths),
    influenza = as.numeric(influenza_deaths)
  )
"""


@validate_call(config=STRICT)
def deaths_scripts(
    states: list[str] | None = None,
    frequency: counts.Frequency = "month",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    request, chosen = counts.resolve_deaths(states, frequency, start, end)
    period = ('pl.col("year")', "year")
    if frequency == "month":
        period = (
            'pl.col("year") + "-" + pl.col("month").str.zfill(2)',
            'sprintf("%s-%02d", year, as.integer(month))',
        )
    return _code(
        "cdc_get_deaths",
        "U.S. deaths, provisional counts",
        request,
        (DEATHS_PY.format(period=period[0]), DEATHS_R.format(period=period[1])),
        _keep(chosen, "period", "state", ["state"]),
        "deaths",
        [counts.LATE_REPORTS, *counts.death_warnings(request.filters["state"])],
    )


STATE_PY = """
# One column a state becomes one row a state.
names = dict(zip(FIELDS[2:], "{names}".split("|"), strict=True))
data = data.unpivot(list(names), index=FIELDS[:2]).select(
    quarter=pl.col("year_and_quarter").str.replace(" ", "-"),
    state=pl.col("variable").replace_strict(names),
    cause=pl.col("cause_of_death"),
    rate=pl.col("value").cast(pl.Float64),
)
"""
STATE_R = """
# One column a state becomes one row a state.
states <- strsplit("{names}", "|", fixed = TRUE)[[1]]
data <- bind_rows(lapply(seq_along(states), \\(i) {{
  transmute(
    data,
    quarter = sub(" ", "-", year_and_quarter),
    state = states[i],
    cause = cause_of_death,
    rate = as.numeric(.data[[fields[i + 2]]])
  )
}}))
"""


@validate_call(config=STRICT)
def state_rate_scripts(
    states: list[str] | None = None,
    causes: list[Cause] | None = None,
    rate_type: state_rates.RateType = "Age-adjusted",
    span: state_rates.Span = "12-month",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    request, chosen, names = state_rates.resolve(
        states, causes, rate_type, span, start, end
    )
    listed = "|".join(names)
    return _code(
        "cdc_get_state_death_rates",
        "Death rates by state, provisional",
        request,
        (STATE_PY.format(names=listed), STATE_R.format(names=listed)),
        _keep(chosen, "quarter", "cause", ["cause", "state"]),
        state_rates.units(rate_type),
        state_rates.rate_warnings(causes, rate_type, span),
    )


LEADING = (
    """
data = data.select(
    year=pl.col("year"),
    state=pl.col("state"),
    cause=pl.col("cause_name"),
    deaths=pl.col("deaths").cast(pl.Int64),
    age_adjusted_rate=pl.col("aadr").cast(pl.Float64),
)
""",
    """
data <- data |>
  transmute(
    year,
    state,
    cause = cause_name,
    deaths = as.numeric(deaths),
    age_adjusted_rate = as.numeric(aadr)
  )
""",
)


@validate_call(config=STRICT)
def leading_scripts(
    states: list[str] | None = None,
    causes: list[FinalCause] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    request, chosen = counts.resolve_leading(states, causes, start, end)
    return _code(
        "cdc_get_leading_causes",
        "Leading causes of death, final",
        request,
        LEADING,
        _keep(chosen, "year", "state", ["state", "-deaths", "cause"]),
        counts.LEADING_UNITS,
        counts.LEADING_WARNINGS,
    )
