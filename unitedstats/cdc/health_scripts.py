"""Python and R scripts for the CDC tools on the health of adults."""

from pydantic import validate_call

from unitedstats.cdc import county_health, health
from unitedstats.cdc.health_measures import (
    COUNTY_CODES,
    CountyMeasure,
    Group,
    RateType,
    StateMeasure,
    units,
)
from unitedstats.cdc.scripts import STRICT, _code
from unitedstats.core.arguments import rows_to_keep
from unitedstats.reproduce.schemas import ReproductionCode

STATE_PYTHON = """
data = data.select(
    year=pl.col("year"),
    state=pl.col("locationdesc").replace("{median}", "{name}"),
    group=pl.col("break_out"),
    percent=pl.col("data_value").cast(pl.Float64).round(6),
    low=pl.col("confidence_limit_low").cast(pl.Float64).round(6),
    high=pl.col("confidence_limit_high").cast(pl.Float64).round(6),
    reason=pl.col("data_value_footnote"),
)
"""
STATE_R = """
data <- data |>
  transmute(
    year,
    state = if_else(locationdesc == "{median}", "{name}", locationdesc),
    group = break_out,
    percent = round(as.numeric(data_value), 6),
    low = round(as.numeric(confidence_limit_low), 6),
    high = round(as.numeric(confidence_limit_high), 6),
    reason = data_value_footnote
  )
"""
COUNTY_PYTHON = """
measures = {{
{python_names}
}}
data = data.select(
    fips=pl.col("locationid"),
    # As CDC writes them, without "County". The row of the nation has none.
    county=pl.col("locationname"),
    state=pl.col("statedesc"),
    measure=pl.col("measureid").replace(measures),
    year=pl.col("year"),
    percent=pl.col("data_value").cast(pl.Float64),
    low=pl.col("low_confidence_limit").cast(pl.Float64),
    high=pl.col("high_confidence_limit").cast(pl.Float64),
)
"""
COUNTY_R = """
measures <- c(
{r_names}
)
data <- data |>
  transmute(
    fips = locationid,
    # As CDC writes them, without "County". The row of the nation has none.
    county = locationname,
    state = statedesc,
    measure = unname(measures[measureid]),
    year,
    percent = as.numeric(data_value),
    low = as.numeric(low_confidence_limit),
    high = as.numeric(high_confidence_limit)
  )
"""
RANK_PYTHON = """\
# The first {keep} counties by {rank_by}, with every figure of each.
first = (
    data.filter(pl.col("measure") == "{rank_by}", pl.col("percent").is_not_null())
    .sort(["percent", "fips"], descending=[{down}, False])
    .head({keep})
    .select("fips")
    .with_row_index("place")
)
data = data.join(first, on="fips").sort(["place", "measure"]).drop("place")"""
RANK_R = """\
# The first {keep} counties by {rank_by}, with every figure of each.
first <- data |>
  filter(measure == "{rank_by}", !is.na(percent)) |>
  arrange({order}, fips) |>
  slice_head(n = {keep}) |>
  transmute(fips, place = row_number())
data <- data |>
  inner_join(first, by = "fips") |>
  arrange(place, measure) |>
  select(-place)"""


@validate_call(config=STRICT)
def state_health_scripts(
    measure: StateMeasure = "obesity",
    states: list[str] | None = None,
    by: Group | None = None,
    rate_type: RateType = "Crude",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    asked = health.resolve(measure, states, by, rate_type, start, end)
    names = {"median": health.MEDIAN, "name": health.MEDIAN_NAME}
    python = r = ""
    if asked.window.start is None and asked.window.end is None:
        python = 'data = data.filter(pl.col("year") == pl.col("year").max())\n'
        r = "data <- filter(data, year == max(year))\n"
    for sign, bound in ((">=", asked.window.start), ("<=", asked.window.end)):
        if bound:
            python += f'data = data.filter(pl.col("year") {sign} "{bound}")\n'
            r += f'data <- filter(data, year {sign} "{bound}")\n'
    python += (
        'data = data.sort(\n    ["year", "percent", "state", "group"],\n'
        "    descending=[True, True, False, False],\n    nulls_last=True,\n)"
    )
    r += "data <- arrange(data, desc(year), desc(percent), state, group)"
    return _code(
        "cdc_get_state_health",
        f"Health of adults by state: {measure}",
        asked.request,
        (STATE_PYTHON.format(**names), STATE_R.format(**names)),
        (python, r),
        units(measure),
        health.static_warnings(measure, by, rate_type, asked),
        "CDC",
    )


@validate_call(config=STRICT)
def county_health_scripts(
    geographies: list[str] | None = None,
    measures: list[CountyMeasure] | None = None,
    rate_type: RateType = "Crude",
    rank_by: CountyMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> ReproductionCode:
    keep = rows_to_keep(rank_by, top, lowest, CountyMeasure)
    asked = county_health.resolve(geographies, measures, rate_type, rank_by)
    codes = {COUNTY_CODES[name]: name for name in asked.measures}
    order = (
        'data = data.sort(["fips", "measure"])',
        "data <- arrange(data, fips, measure)",
    )
    if rank_by:
        order = (
            RANK_PYTHON.format(keep=keep, rank_by=rank_by, down=not lowest),
            RANK_R.format(
                keep=keep,
                rank_by=rank_by,
                order="percent" if lowest else "desc(percent)",
            ),
        )
    return _code(
        "cdc_get_county_health",
        "Health of adults by county, estimates from a model",
        asked.request,
        (
            COUNTY_PYTHON.format(
                python_names="\n".join(f'    "{c}": "{n}",' for c, n in codes.items())
            ),
            COUNTY_R.format(
                r_names=",\n".join(f'  {c} = "{n}"' for c, n in codes.items())
            ),
        ),
        order,
        "; ".join(f"{name}: {units(name)}" for name in asked.measures),
        county_health.static_warnings(asked, rate_type),
        "CDC",
    )
