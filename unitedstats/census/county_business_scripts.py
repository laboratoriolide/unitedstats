"""Python and R scripts for census_get_county_business. See scripts.py for the rules."""

import json

from pydantic import validate_call

from unitedstats.census import constants, county_business
from unitedstats.census.schemas import BusinessIndustry, BusinessMeasure
from unitedstats.census.scripts import AGENT, STRICT, r_strings, script_header
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON = """\
{header}
# 0. Setup ----

import urllib.request
import zipfile
from pathlib import Path

import polars as pl

URL = "{url}"
# Names of the counties. The older file has those that Census replaced since.
NAMES_URL = "{names_url}"
# "------" is every industry. Others are the first digits of a NAICS code.
INDUSTRY = "{industry}"
# State and county codes, or their first digits. "" is every county.
PLACES = {places}

# 1. Fetch, keeping the raw files ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def fetch(url):
    path = raw_dir / url.rsplit("/", 1)[1]
    request = urllib.request.Request(url, headers={{"User-Agent": "{agent}"}})
    with urllib.request.urlopen(request, timeout=300) as response:
        path.write_bytes(response.read())
    return path


with zipfile.ZipFile(fetch(URL)) as folder:
    rows = pl.read_csv(
        folder.read(folder.namelist()[0]),
        columns=["fipstate", "fipscty", "naics", "emp_nf", "emp", "ap_nf", "ap", "est"],
        infer_schema=False,
    )
names = pl.concat(
    pl.read_csv(
        fetch(f"{{NAMES_URL}}/{{file}}").read_bytes().decode("latin-1").encode(),
        infer_schema=False,
    )
    for file in ("georef22.txt", "georef17.txt")
)

# 2. Prepare ----

code = pl.col("fipstate") + pl.col("fipscty")
names = names.select(code=code, geography="county_name").unique(
    "code", keep="first", maintain_order=True
)
# D and S mark a figure that Census withholds, and writes as zero.
withheld = ["D", "S", "N"]
data = (
    # 999 is no county: employers with no fixed place in the state.
    rows.filter(pl.col("naics") == INDUSTRY, pl.col("fipscty") != "999")
    .select(
        code=code,
        jobs=pl.when(~pl.col("emp_nf").is_in(withheld)).then(pl.col("emp").cast(int)),
        # Thousands of dollars.
        annual_payroll=pl.when(~pl.col("ap_nf").is_in(withheld)).then(
            pl.col("ap").cast(int)
        ),
        establishments=pl.col("est").cast(int),
        jobs_noise="emp_nf",
        payroll_noise="ap_nf",
    )
    .filter(pl.any_horizontal(pl.col("code").str.starts_with(p) for p in PLACES))
    .with_columns(
        pay_per_job=pl.when(pl.col("jobs") > 0, pl.col("annual_payroll") > 0).then(
            (pl.col("annual_payroll") * 1000 / pl.col("jobs")).round()
        )
    )
    .join(names, on="code", how="left")
{finish}
)
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)

url <- "{url}"
# Names of the counties. The older file has those that Census replaced since.
names_url <- "{names_url}"
# "------" is every industry. Others are the first digits of a NAICS code.
industry <- "{industry}"
# State and county codes, or their first digits. "" is every county.
places <- c({places})

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
options(HTTPUserAgent = "{agent}", timeout = 300)

# 1. Fetch, keeping the raw files ----

fetch <- function(url) {{
  path <- file.path("data/raw", basename(url))
  download.file(url, path, mode = "wb", quiet = TRUE)
  path
}}

lines <- readLines(unz(fetch(url), sub("zip$", "txt", basename(url))))
# The third column is the industry. Most of the million rows are other ones.
kept <- startsWith(substring(lines, 12), paste0('"', industry, '"'))
rows <- read.csv(text = c(lines[1], lines[kept]), colClasses = "character")
names <- bind_rows(lapply(c("georef22.txt", "georef17.txt"), function(file) {{
  read.csv(
    fetch(paste0(names_url, "/", file)),
    colClasses = "character", fileEncoding = "latin1"
  )
}}))

# 2. Prepare ----

names <- names |>
  transmute(code = paste0(fipstate, fipscty), geography = county_name) |>
  distinct(code, .keep_all = TRUE)
# D and S mark a figure that Census withholds, and writes as zero.
figure <- function(text, flag) {{
  if_else(flag %in% c("D", "S", "N"), NA, as.numeric(text))
}}
data <- rows |>
  # 999 is no county: employers with no fixed place in the state.
  filter(fipscty != "999") |>
  transmute(
    code = paste0(fipstate, fipscty),
    jobs = figure(emp, emp_nf),
    annual_payroll = figure(ap, ap_nf), # thousands of dollars
    establishments = as.numeric(est),
    jobs_noise = emp_nf,
    payroll_noise = ap_nf,
    pay_per_job = if_else(
      jobs > 0 & annual_payroll > 0, round(annual_payroll * 1000 / jobs), NA
    )
  ) |>
  filter(Reduce(`|`, lapply(places, function(p) startsWith(code, p)))) |>
  left_join(names, by = "code") |>
{finish}
print(data)
"""


@validate_call(config=STRICT)
def county_business_scripts(
    geographies: list[str] | None = None,
    year: int | None = None,
    industry: BusinessIndustry = "all",
    rank_by: BusinessMeasure | None = None,
    top: int | None = None,
    lowest: bool = False,
    min_jobs: int | None = None,
) -> ReproductionCode:
    if year is None:
        raise InvalidInput(
            "Give `year`, as in the result, so the script always reads the same file."
        )
    county_business.check_year(year)
    selection = county_business.read_places(geographies)
    keep = rows_to_keep(rank_by, top, lowest, BusinessMeasure)
    needed = county_business.fewest_jobs(rank_by, industry, min_jobs)
    places = [state for _, state in selection.groups]
    for wanted in [*selection.geo_ids, *selection.names]:
        code = county_business.code_of(wanted)
        if not code:
            raise InvalidInput(f"No county is called {wanted!r}.")
        places.append(code)
    if rank_by:
        python_finish = (
            f'    .filter(pl.col("{rank_by}").is_not_null()'
            + (f', pl.col("jobs") >= {needed}' if needed else "")
            + ")\n"
            f'    .sort(["{rank_by}", "code"], descending=[{not lowest}, False])\n'
            f"    .head({keep})"
        )
        order = rank_by if lowest else f"desc({rank_by})"
        r_finish = (
            f"  filter(!is.na({rank_by})"
            + (f", jobs >= {needed}" if needed else "")
            + ") |>\n"
            f"  arrange({order}, code) |>\n"
            f"  head({keep})"
        )
    else:
        python_finish, r_finish = '    .sort("code")', "  arrange(code)"
    shared = {
        "header": script_header(
            "Jobs, payroll and pay per job of counties",
            "census_get_county_business",
            county_business.SOURCE,
        ),
        "agent": AGENT,
        "url": county_business.url(year),
        "names_url": constants.COUNTY_BUSINESS_NAMES,
        "industry": county_business.INDUSTRIES[industry],
    }
    python = PYTHON.format(**shared, places=json.dumps(places), finish=python_finish)
    r = R.format(**shared, places=r_strings(places), finish=r_finish)
    units = "; ".join(f"{m}: {text}" for m, text in county_business.UNITS.items())
    return ReproductionCode(
        tool="census_get_county_business",
        source_url=county_business.url(year),
        scripts=[
            Script(language="python", code=python, packages=["polars"]),
            Script(language="r", code=r, packages=["dplyr"]),
        ],
        notes=[
            f"Units: {units}.",
            *county_business.static_warnings(year, industry, rank_by),
        ],
    )
