"""Python and R scripts for the CMS tools.

Places and dates are checked against the tools' own rules, and the rest goes through
json.dumps, whose strings are valid in Python and R.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.cms import constants, medicaid, medicare
from unitedstats.cms.client import MEDICAID, MEDICARE, Filter, url
from unitedstats.cms.constants import NATION
from unitedstats.cms.medicaid import Reports
from unitedstats.cms.medicare import Measure
from unitedstats.cms.places import Frequency, check_dates, read_places
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

HEADER = """\
# {title}
# Written by UnitedStats ({tool}) on {today}
# Source: Centers for Medicare & Medicaid Services (no key)
# {page}
# Output: `data`, and the raw files in data/raw/

# 0. Setup ----
"""

PYTHON_MEDICARE = """
import json
import urllib.request
from pathlib import Path

import polars as pl

# Each asks CMS's address for the latest release for some rows and columns.
URLS = {urls}
MEASURES = {measures}
START, END = "{start}", "{end}"
# Counties asked for by name, in small letters. None keeps every row.
COUNTIES = {counties}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)

# 1. Fetch, keeping the raw replies ----

records = []
for number, url in enumerate(URLS, 1):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read()
    (raw_dir / f"medicare-{{number}}.json").write_bytes(raw)
    for row in json.loads(raw):
        place = row["BENE_STATE_DESC"].replace("National", "United States")
        if row["BENE_GEO_LVL"] == "County":
            place = f"{{row['BENE_COUNTY_DESC']}}, {{place}}"
            # People whose county CMS does not know.
            if place.startswith("Unknown,"):
                continue
            if COUNTIES and place.lower() not in COUNTIES:
                continue
        month = row["MONTH"][:3]
        month = f"-{{MONTHS.index(month) + 1:02}}" if month in MONTHS else ""
        # CMS hides counts of 1 to 10 with an asterisk.
        values = [None if row[c] == "*" else int(row[c]) for c in MEASURES.values()]
        records.append([place, row["YEAR"] + month, *values])

# 2. Prepare ----

data = (
    pl.DataFrame(records, schema=["place", "period", *MEASURES], orient="row")
    .unique()
    .filter(pl.col("period").is_between(pl.lit(START), pl.lit(END)))
    .with_columns(
        medicare_advantage_percent=(
            100 * pl.col("medicare_advantage") / pl.col("beneficiaries")
        ).round(1)
    )
)
{finish}
print(data)
"""

R_MEDICARE = """
library(dplyr)
library(httr2)
library(jsonlite)

# Each asks CMS's address for the latest release for some rows and columns.
urls <- c(
{r_urls}
)
measures <- c({r_measures})
start <- "{start}"
end <- "{end}"
# Counties asked for by name, in small letters. NULL keeps every row.
counties <- {r_counties}

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

# 1. Fetch, keeping the raw replies ----

rows <- bind_rows(lapply(seq_along(urls), function(number) {{
  path <- sprintf("data/raw/medicare-%d.json", number)
  request(urls[number]) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  as_tibble(fromJSON(path))
}}))

# 2. Prepare ----

is_county <- rows$BENE_GEO_LVL == "County"
state <- sub("National", "United States", rows$BENE_STATE_DESC)
month <- match(rows$MONTH, month.name)
# CMS hides counts of 1 to 10 with an asterisk.
number <- function(text) suppressWarnings(as.numeric(text))
data <- tibble(
  place = if_else(is_county, paste0(rows$BENE_COUNTY_DESC, ", ", state), state),
  period = paste0(rows$YEAR, if_else(is.na(month), "", sprintf("-%02d", month))),
  as_tibble(lapply(measures, function(column) number(rows[[column]])))
) |>
  filter(
    !is_county | is.null(counties) | tolower(place) %in% counties,
    # People whose county CMS does not know.
    !startsWith(place, "Unknown,"),
    period >= start,
    period <= end
  ) |>
  distinct() |>
  mutate(
    medicare_advantage_percent = round(100 * medicare_advantage / beneficiaries, 1)
  )
{r_finish}
print(data)
"""

PYTHON_MEDICAID = """
import json
import urllib.request
from pathlib import Path

import polars as pl

# The record of the dataset, which names the file of the newest release.
RECORD = "{record}"
PLACES = {places}
START, END = "{start}", "{end}"
MEASURES = {measures}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def download(url):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


# 1. Fetch, keeping the raw file ----

url = json.loads(download(RECORD))["distribution"][0]["downloadURL"]
path = raw_dir / "medicaid.csv"
path.write_bytes(download(url))

# 2. Prepare ----

period = pl.col("Reporting Period")
states = pl.read_csv(path, infer_schema=False).select(
    place="State Name",
    period=pl.concat_str(period.str.head(4), pl.lit("-"), period.str.slice(4)),
    report=pl.col("Preliminary or Updated").replace(
        {{"P": "preliminary", "U": "updated"}}
    ),
    # A state that gave no figure has nothing, or 0 and a note.
    **{{
        name: pl.col(column).cast(pl.Int64).replace(0, None)
        for name, column in MEASURES.items()
    }},
)
# The nation is the sum of the 50 states and the District of Columbia.
nation = (
    states.group_by("period", "report")
    .agg(pl.col(*MEASURES).sum().replace(0, None))
    .select(pl.lit("United States").alias("place"), pl.all())
)
data = pl.concat([states, nation]).filter(
    pl.col("place").is_in(PLACES),
    pl.col("period").is_between(pl.lit(START), pl.lit(END)),
)
first = data.filter(pl.col("report") == "preliminary")
{choose}
data = data.join(
    first.select("place", "period", preliminary_total="total"),
    on=["place", "period"],
    how="left",
).sort(["period", "total"], descending=True, nulls_last=True)
print(data)
"""

R_MEDICAID = """
library(dplyr)
library(httr2)
library(jsonlite)

# The record of the dataset, which names the file of the newest release.
record <- "{record}"
places <- c({r_places})
start <- "{start}"
end <- "{end}"
measures <- c({r_measures})

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

download <- function(url, path) {{
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  path
}}

# 1. Fetch, keeping the raw file ----

found <- fromJSON(download(record, "data/raw/medicaid.json"), simplifyVector = FALSE)
path <- download(found$distribution[[1]]$downloadURL, "data/raw/medicaid.csv")

# 2. Prepare ----

raw <- read.csv(
  path,
  colClasses = "character", check.names = FALSE, fileEncoding = "UTF-8"
)
states <- tibble(
  place = raw[["State Name"]],
  period = sub("^(....)", "\\\\1-", raw[["Reporting Period"]]),
  report = c(P = "preliminary", U = "updated")[raw[["Preliminary or Updated"]]],
  # A state that gave no figure has nothing, or 0 and a note.
  as_tibble(lapply(measures, function(name) na_if(as.numeric(raw[[name]]), 0)))
)
# The nation is the sum of the 50 states and the District of Columbia.
nation <- states |>
  group_by(period, report) |>
  summarise(
    across(all_of(names(measures)), ~ na_if(sum(.x, na.rm = TRUE), 0)),
    .groups = "drop"
  ) |>
  mutate(place = "United States")
data <- bind_rows(states, nation) |>
  filter(place %in% places, period >= start, period <= end)
first <- data |>
  filter(report == "preliminary") |>
  select(place, period, preliminary_total = total)
{r_choose}
data <- data |>
  left_join(first, by = c("place", "period")) |>
  arrange(desc(period), desc(total))
print(data)
"""

NEEDS_DATES = (
    "Give `start` and `end`, as in the result, so that the script always reads the "
    "same periods."
)
WRITTEN = (
    "The script finds a county only as CMS writes it, accents included. If one is "
    "missing, copy its name from `place` in the result."
)
REVISED = "CMS replaces these data every month, so a later run can give other figures."


def _strings(values: list[str]) -> str:
    return ", ".join(json.dumps(v, ensure_ascii=False) for v in values)


def _pairs(values: dict[str, str]) -> str:
    return ", ".join(f"{name} = {json.dumps(text)}" for name, text in values.items())


def _header(title: str, tool: str, page: str) -> str:
    today = f"{datetime.now(UTC):%Y-%m-%d}"
    return HEADER.format(title=title, tool=tool, today=today, page=page)


def _ends(year: int, start: str, end: str) -> tuple[str, str]:
    """The part of a year that is between start and end."""
    if "-" not in start:
        return f"{year}", f"{year}"
    return max(start, f"{year}-01"), min(end, f"{year}-12")


@validate_call(config=STRICT)
def medicare_scripts(
    places: list[str] | None = None,
    frequency: Frequency = "month",
    start: str | None = None,
    end: str | None = None,
    rank_by: Measure | None = None,
    top: int | None = None,
    lowest: bool = False,
) -> ReproductionCode:
    selection = read_places(places or [NATION])
    keep = medicare.check_ranking(rank_by, top, lowest, selection)
    start, end = check_dates(start, end, frequency)
    if start is None or end is None:
        raise InvalidInput(NEEDS_DATES)
    if rank_by and start != end:
        raise InvalidInput(f"Give one {frequency} to rank by, as start and end.")
    dates = medicare.when(start, end)
    requests: list[list[Filter]] = []
    if selection.nation:
        requests.append([*medicare.NATIONAL, *dates])
    if selection.states:
        requests.append([*medicare.of_states(selection.states), *dates])
    first_year = max(int(start[:4]), medicare.FIRST_YEAR)
    last_year = min(int(end[:4]), datetime.now(UTC).year)
    for state in dict.fromkeys(
        [*(state for _, state in selection.counties), *selection.all_counties]
    ):
        # The API gives 5,000 rows at a time, which a year of any state's counties fits.
        requests += [
            [*medicare.of_counties([state]), *medicare.when(first, last)]
            for year in range(first_year, last_year + 1)
            for first, last in [_ends(year, start, end)]
        ]
    counties = None
    if selection.counties and not selection.all_counties:
        counties = [
            f"{name}, {state}".lower()
            for text, state in selection.counties
            for name in medicare.spellings(text)
        ]
    elif selection.counties:
        raise InvalidInput(
            "Ask for the counties by name in one script and for all of a state's in "
            "another."
        )
    if rank_by:
        python_finish = (
            f'data = data.drop_nulls("{rank_by}").sort(\n'
            f'    ["{rank_by}", "place"], descending=[{not lowest}, False]\n'
            f").head({keep})"
        )
        order = rank_by if lowest else f"desc({rank_by})"
        r_finish = (
            f"data <- data |>\n  filter(!is.na({rank_by})) |>\n"
            f"  arrange({order}, place) |>\n  head({keep})"
        )
    else:
        python_finish = (
            'data = data.sort(["period", "beneficiaries"], descending=True, '
            "nulls_last=True)"
        )
        r_finish = "data <- arrange(data, desc(period), desc(beneficiaries))"
    header = _header(
        "People enrolled in Medicare",
        "cms_get_medicare_enrollment",
        constants.MEDICARE_PAGE,
    )
    urls = [url(filters) for filters in requests]
    python = PYTHON_MEDICARE.format(
        start=start,
        end=end,
        urls="[\n" + "".join(f"    {json.dumps(u)},\n" for u in urls) + "]",
        measures=json.dumps(MEDICARE),
        counties=json.dumps(counties, ensure_ascii=False) if counties else None,
        finish=python_finish,
    )
    r = R_MEDICARE.format(
        start=start,
        end=end,
        r_urls=",\n".join(f"  {json.dumps(u)}" for u in urls),
        r_measures=_pairs(MEDICARE),
        r_counties=f"c({_strings(counties)})" if counties else "NULL",
        r_finish=r_finish,
    )
    return ReproductionCode(
        tool="cms_get_medicare_enrollment",
        source_url=constants.MEDICARE_API,
        scripts=[
            Script(language="python", code=header + python, packages=["polars"]),
            Script(
                language="r", code=header + r, packages=["dplyr", "httr2", "jsonlite"]
            ),
        ],
        notes=[
            "Units: people, and medicare_advantage_percent in percent.",
            *medicare.static_warnings(selection, frequency, rank_by),
            *([WRITTEN] if counties else []),
            REVISED,
            constants.LICENCE,
        ],
    )


@validate_call(config=STRICT)
def medicaid_scripts(
    places: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    report: Reports = "latest",
) -> ReproductionCode:
    names = medicaid.resolve(places or [NATION])
    start, end = check_dates(start, end, "month")
    if start is None or end is None:
        raise InvalidInput(NEEDS_DATES)
    if report == "latest":
        python_choose = (
            "# The updated report of each month, once there is one.\n"
            'data = data.sort("report", descending=True).unique(\n'
            '    ["place", "period"], keep="first", maintain_order=True\n)'
        )
        r_choose = (
            "# The updated report of each month, once there is one.\n"
            "data <- data |>\n  arrange(desc(report)) |>\n"
            "  distinct(place, period, .keep_all = TRUE)"
        )
    else:
        python_choose = "data = first"
        r_choose = 'data <- filter(data, report == "preliminary")'
    shared = {"record": constants.MEDICAID_RECORD, "start": start, "end": end}
    header = _header(
        "People enrolled in Medicaid and CHIP",
        "cms_get_medicaid_enrollment",
        constants.MEDICAID_PAGE,
    )
    python = PYTHON_MEDICAID.format(
        **shared,
        places=json.dumps(names),
        measures=json.dumps(MEDICAID),
        choose=python_choose,
    )
    r = R_MEDICAID.format(
        **shared,
        r_places=_strings(names),
        r_measures=_pairs(MEDICAID),
        r_choose=r_choose,
    )
    return ReproductionCode(
        tool="cms_get_medicaid_enrollment",
        source_url=constants.MEDICAID_RECORD,
        scripts=[
            Script(language="python", code=header + python, packages=["polars"]),
            Script(
                language="r", code=header + r, packages=["dplyr", "httr2", "jsonlite"]
            ),
        ],
        notes=[
            "Units: people.",
            *medicaid.static_warnings(names),
            medicaid.FIRST,
            *(b.text for b in medicaid.BREAKS if b.state in names or b.national),
            (
                "The state's notes on its figures are in the columns of the raw file "
                "that end in 'footnotes'."
            ),
            REVISED,
            constants.LICENCE,
        ],
    )
