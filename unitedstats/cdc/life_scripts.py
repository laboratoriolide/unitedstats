"""Python and R scripts for life expectancy.

The figures copied from CDC's reports are written into the script. The rest are
downloaded from data.cdc.gov, as the tools do. The text of the caller in a script is
limited to checked years and to names from fixed lists.
"""

from datetime import UTC, datetime

from pydantic import validate_call

from unitedstats.cdc import life
from unitedstats.cdc.constants import NATION
from unitedstats.cdc.life_tables import COPIED_ON
from unitedstats.cdc.scripts import STRICT
from unitedstats.reproduce.schemas import ReproductionCode, Script

COLUMNS = "year|state|sex|life_expectancy|standard_error"

PYTHON = '''\
{header}
# 0. Setup ----

import io
import json
import urllib.request
from pathlib import Path

import polars as pl

RAW = Path("data/raw")
RAW.mkdir(parents=True, exist_ok=True)
TYPES = {{"life_expectancy": pl.Float64, "standard_error": pl.Float64}}


def fetch(name, url, fields):
    """Download one dataset, keep the raw reply, and return it as text."""
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read()
    (RAW / f"{{name}}.json").write_bytes(raw)
    return pl.DataFrame(json.loads(raw), schema=dict.fromkeys(fields, pl.String))


# 1. Figures copied from CDC's reports on {copied_on} ----

copied = """\\
{copied}
"""
parts = [
    pl.read_csv(
        io.StringIO(copied),
        separator="|",
        schema=dict.fromkeys(["year", "state", "sex"], pl.String) | TYPES,
    )
]

# 2. Figures from data.cdc.gov ----
{downloads}
# 3. Prepare ----

data = (
    pl.concat(parts)
    .with_columns(pl.col("sex").replace(["Total", "Both Sexes"], "Both sexes"))
    .filter(pl.col("year").is_between(pl.lit("{first}"), pl.lit("{last}")))
    .sort(
        ["year", "sex", "life_expectancy", "state"],
        descending=[True, False, True, False],
    )
)
print(data)
'''

PYTHON_DOWNLOAD = """
raw = fetch("{name}", "{url}", {fields}){python_only}
parts.append(
    raw.select(
        year={year},
        state={state},
        sex=pl.col("sex"),
        life_expectancy=pl.col("{figure}").cast(pl.Float64),
        standard_error={error}.cast(pl.Float64),
    )
)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

raw_dir <- "data/raw"
dir.create(raw_dir, recursive = TRUE, showWarnings = FALSE)

# Download one dataset, keep the raw reply, and return it as text.
fetch <- function(name, url, fields) {{
  path <- file.path(raw_dir, paste0(name, ".json"))
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  raw <- as_tibble(fromJSON(path))
  raw[setdiff(fields, names(raw))] <- NA_character_
  raw
}}

# 1. Figures copied from CDC's reports on {copied_on} ----

copied <- "{copied}"
parts <- list(as_tibble(read.table(
  text = copied, header = TRUE, sep = "|", quote = "", na.strings = "",
  colClasses = c("character", "character", "character", "numeric", "numeric")
)))

# 2. Figures from data.cdc.gov ----
{downloads}
# 3. Prepare ----

data <- bind_rows(parts) |>
  mutate(sex = if_else(sex %in% c("Total", "Both Sexes"), "Both sexes", sex)) |>
  filter(year >= "{first}", year <= "{last}") |>
  arrange(desc(year), sex, desc(life_expectancy), state)
print(data)
"""

R_DOWNLOAD = """
raw <- fetch("{name}", "{url}", {fields}){r_only}
parts[[length(parts) + 1]] <- transmute(
  raw,
  year = {year},
  state = {state},
  sex,
  life_expectancy = as.numeric({figure}),
  standard_error = as.numeric({error})
)
"""


def _download(download: life.Download) -> tuple[str, str]:
    dataset, year = download.request.dataset, download.year
    if year is None:
        name, figure = "nation", dataset.fields[2]
        python = {
            "year": 'pl.col("year")',
            "state": f'pl.lit("{NATION}")',
            "error": "pl.lit(None)",
            # The copies hold the years from this one on.
            "python_only": f'.filter(pl.col("year") < "{life.FIRST_COPIED}")',
        }
        r = {
            "year": "year",
            "state": f'"{NATION}"',
            "error": "NA",
            "r_only": f' |>\n  filter(year < "{life.FIRST_COPIED}")',
        }
    else:
        place, _, figure, error = dataset.fields
        name = f"states_{year}"
        python = {
            "year": f'pl.lit("{year}")',
            "state": f'pl.col("{place}")',
            "error": f'pl.col("{error}")',
            "python_only": "",
        }
        r = {"year": f'"{year}"', "state": place, "error": error, "r_only": ""}
    shared = {"name": name, "url": download.request.url, "figure": figure}
    listed = ", ".join(f'"{field}"' for field in dataset.fields)
    return (
        PYTHON_DOWNLOAD.format(fields=f"[{listed}]", **shared, **python),
        R_DOWNLOAD.format(fields=f"c({listed})", **shared, **r),
    )


def _code(tool: str, title: str, plan: life.Plan, by_state: bool) -> ReproductionCode:
    copied = "\n".join(
        [
            COLUMNS,
            *(
                f"{r.year}|{r.state}|{r.sex}|{r.life_expectancy}|"
                f"{'' if r.standard_error is None else r.standard_error}"
                for r in plan.copied
            ),
        ]
    )
    pages = [d.request.dataset.page for d in plan.downloads]
    pages += [report.url for report in plan.reports]
    header = "\n".join(
        [
            f"# {title}",
            f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}",
            "# Source: CDC, National Center for Health Statistics",
            *(f"# {page}" for page in dict.fromkeys(pages)),
            "# Output: `data`, and the raw replies in data/raw/",
            "",
        ]
    )
    downloads = [_download(d) for d in plan.downloads]
    python, r = (
        template.format(
            header=header,
            tool=tool,
            copied=copied,
            copied_on=COPIED_ON,
            downloads="".join(d[i] for d in downloads) or "\n# None for these years.\n",
            first=plan.first,
            last=plan.last,
        )
        for i, template in enumerate((PYTHON, R))
    )
    return ReproductionCode(
        tool=tool,
        source_url=plan.downloads[0].request.url if plan.downloads else pages[0],
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr", "httr2", "jsonlite"]),
        ],
        notes=[f"Units: {life.UNITS}.", *life.warnings(plan, by_state)],
    )


@validate_call(config=STRICT)
def nation_scripts(
    sexes: list[life.Sex] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    return _code(
        "cdc_get_life_expectancy",
        "U.S. life expectancy at birth",
        life.resolve_nation(sexes, start, end),
        False,
    )


@validate_call(config=STRICT)
def state_scripts(
    states: list[str] | None = None,
    sexes: list[life.Sex] | None = None,
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    return _code(
        "cdc_get_state_life_expectancy",
        "Life expectancy at birth by state",
        life.resolve_states(states, sexes, start, end),
        True,
    )
