"""Python and R scripts for the ERS tools.

The files' addresses change, so each script finds its file on the ERS page. What a
caller types is written with json.dumps or checked against a fixed list, so nothing
of it can become code.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.core.errors import InvalidInput
from unitedstats.ers import constants, security
from unitedstats.ers.constants import (
    ANNUAL_FILES,
    DEFAULT_YEARS,
    FARM_FILES,
    FARM_PAGE,
    FOOD_PAGE,
    FORECAST_FILES,
    NATION,
    OUTLOOK_FILES,
    SECURITY_FILE,
    SECURITY_PAGE,
    STATES,
    Stage,
)
from unitedstats.ers.farm import resolve_series
from unitedstats.ers.files import check_years, place_name, resolve_places
from unitedstats.ers.food import FORECASTS, MEANING
from unitedstats.reproduce.schemas import ReproductionCode, Script

PYTHON_START = """\
{header}
# 0. Setup ----

{imports}

SITE = "https://www.ers.usda.gov"
PAGE = {page}
{settings}

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)


def download(url):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def fetch(name):
    \"\"\"Save the newest file on the page whose name fits, and return its path.\"\"\"
    page = download(PAGE).decode()
    links = re.findall(rf'href="[^"]*?(/media/\\d+/({{name}})[^"]*)"', page)
    if not links:
        raise SystemExit(f"{{PAGE}} no longer links to {{name}}")
    address, file = links[0]
    path = raw_dir / file
    path.write_bytes(download(SITE + address))
    return path

"""

R_START = """\
{header}
# 0. Setup ----

{imports}

site <- "https://www.ers.usda.gov"
page <- {page}
{settings}

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)

download <- function(url, path) {{
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  path
}}

# Saves the newest file on the page whose name fits, and returns its path.
fetch <- function(name) {{
  html <- paste(readLines(download(page, tempfile()), warn = FALSE), collapse = " ")
  pattern <- paste0("/media/[0-9]+/", name, "[^\\"]*")
  address <- regmatches(html, regexpr(pattern, html))
  if (length(address) == 0) stop(page, " no longer links to ", name)
  file <- sub("[?].*", "", basename(address))
  download(paste0(site, address), file.path("data/raw", file))
}}

"""

PYTHON_CHOOSE = '''\
def choose(names):
    """The items asked for: by their name, or else those that contain the words."""
    names = names.unique().to_list()
    found = []
    for item in ITEMS:
        text = item.lower().removesuffix("s")
        exact = [n for n in names if n.lower().removesuffix("s") == text]
        words = [w.removesuffix("s") for w in re.findall(r"[a-z]+", item.lower())]
        found += exact or [
            n for n in names if words and all(w in n.lower() for w in words)
        ]
    return found if ITEMS else names

'''

R_CHOOSE = """\
# The items asked for: by their name, or else those that contain the words.
choose <- function(names) {{
  names <- unique(names)
  if (length(items) == 0) return(names)
  unlist(lapply(sub("s$", "", tolower(items)), function(text) {{
    exact <- names[sub("s$", "", tolower(names)) == text]
    if (length(exact) > 0) return(exact)
    words <- sub("s$", "", regmatches(text, gregexpr("[a-z]+", text))[[1]])
    has <- lapply(words, function(word) grepl(word, tolower(names), fixed = TRUE))
    if (length(words) > 0) names[Reduce(`&`, has)]
  }}))
}}

"""

PYTHON_PRICES = """\
# 1. Fetch ----

outlook = pl.read_csv(fetch(OUTLOOK), infer_schema=False)
annual = pl.read_csv(fetch(ANNUAL), infer_schema=False)

# 2. Prepare ----

# The columns before Attribute hold the item and the groups it belongs to.
levels = outlook.columns[: outlook.columns.index("Attribute")]
data = outlook.select(
    pl.coalesce([pl.col(c).replace("", None) for c in reversed(levels)]).alias("item"),
    pl.col("Attribute").alias("measure"),
    pl.col("Value").replace("", None).cast(pl.Float64).alias("percent"),
)
history = annual.select(
    pl.col(annual.columns[0]).alias("item"),
    pl.col("Year").cast(pl.Int64).alias("year"),
    pl.col("Percent change").replace("", None).cast(pl.Float64).alias("percent"),
)
data = data.filter(pl.col("item").is_in(choose(data["item"])))
history = history.filter(pl.col("item").is_in(choose(history["item"])))
print(data)
print(history)
"""

R_PRICES = """\
# 1. Fetch ----

read <- function(path) {{
  read.csv(path, check.names = FALSE, fileEncoding = "UTF-8-BOM", na.strings = "")
}}
outlook <- read(fetch(outlook_file))
annual <- read(fetch(annual_file))

# 2. Prepare ----

# The columns before Attribute hold the item and the groups it belongs to.
levels <- outlook[seq_len(which(names(outlook) == "Attribute") - 1)]
levels[] <- lapply(levels, as.character)
data <- tibble(
  item = do.call(coalesce, rev(unname(as.list(levels)))),
  measure = outlook$Attribute,
  percent = outlook$Value
)
history <- tibble(
  item = annual[[1]],
  year = annual$Year,
  percent = annual$`Percent change`
)
data <- filter(data, item %in% choose(item))
history <- filter(history, item %in% choose(item))
print(data)
print(history)
"""

PYTHON_FORECASTS = """\
# 1. Fetch ----

raw = pl.read_csv(fetch(FORECASTS), infer_schema=False)

# 2. Prepare ----

data = (
    raw.filter(
        pl.col(raw.columns[0]).is_in(choose(raw[raw.columns[0]])),
        pl.col("Year being forecast") == str(YEAR),
        pl.col("Forecast percent change") != "",
    )
    .select(
        pl.col(raw.columns[0]).alias("item"),
        pl.col("Year of forecast").cast(pl.Int64).alias("year_made"),
        pl.col("Month of forecast").cast(pl.Int64).alias("month_made"),
        pl.col("Forecast percent change").cast(pl.Float64).alias("percent"),
    )
    # The file labels some months wrongly, so size tells the three values apart.
    # A month that lacks one of them is left out.
    .filter(pl.len().over(["item", "year_made", "month_made"]) == 3)
    .with_columns(
        pl.col("percent")
        .rank("ordinal")
        .over(["item", "year_made", "month_made"])
        .cast(pl.Int64)
        .replace_strict({{1: "lower", 2: "midpoint", 3: "upper"}})
        .alias("bound")
    )
    .sort(
        ["item", "year_made", "month_made", "bound"],
        descending=[False, True, True, False],
    )
)
print(data)
"""

R_FORECASTS = """\
# 1. Fetch ----

raw <- read.csv(
  fetch(forecasts_file),
  check.names = FALSE, fileEncoding = "UTF-8-BOM", na.strings = ""
)

# 2. Prepare ----

data <- tibble(
  item = raw[[1]],
  year = raw$`Year being forecast`,
  year_made = raw$`Year of forecast`,
  month_made = raw$`Month of forecast`,
  percent = raw$`Forecast percent change`
) |>
  filter(item %in% choose(item), year == wanted_year, !is.na(percent)) |>
  # The file labels some months wrongly, so size tells the three values apart.
  # A month that lacks one of them is left out.
  group_by(item, year_made, month_made) |>
  filter(n() == 3) |>
  mutate(bound = c("lower", "midpoint", "upper")[row_number(percent)]) |>
  ungroup() |>
  arrange(item, desc(year_made), desc(month_made), bound)
print(data)
"""

PYTHON_FARM = """\
# 1. Fetch ----

path = fetch(RELEASE)
with zipfile.ZipFile(path) as archive:
    # 110 MB unzipped.
    raw = pl.read_csv(
        archive.read(archive.namelist()[0]).decode("cp1252").encode(),
        infer_schema=False,
    )

# 2. Prepare ----

data = (
    raw.filter(pl.col("State").is_in(STATES))
    .select(
        # The key holds the state: FIAUSNTFI--P is series FIANTFI--P for the US.
        (pl.col("artificialKey").str.slice(0, 3) + pl.col("artificialKey").str.slice(5))
        .alias("series"),
        pl.col("State").alias("state"),
        pl.col("Year").cast(pl.Int64).alias("year"),
        pl.col("Amount").cast(pl.Float64).alias("value"),
        pl.col("unit_desc").str.strip_chars().alias("unit"),
        pl.col("ChainType_GDP_Deflator")
        .replace("", None)
        .cast(pl.Float64)
        .alias("price_index"),
    )
    .filter(pl.col("series").is_in(SERIES))
)
# ERS forecasts the years after the last one with figures for states, which are for the
# nation only.
LAST_ESTIMATE = (
    raw.filter(pl.col("State") != "US")["Year"].cast(pl.Int64).max()
)
LAST = END_YEAR or LAST_ESTIMATE + (2 if STATES == ["US"] else 0)
data = (
    data.filter(pl.col("year").is_between(START_YEAR or LAST - EARLIER, LAST))
    .with_columns(forecast=pl.col("year") > LAST_ESTIMATE)
    .sort(["series", "state", "year"], descending=[False, False, True])
)
if CONSTANT_DOLLARS:
    # In dollars of the year whose price index is 100. Ratios do not change.
    data = data.with_columns(
        constant_dollars=pl.when(pl.col("unit").str.contains("$", literal=True))
        .then((pl.col("value") / pl.col("price_index") * 100).round(1))
        .otherwise("value")
    )
print(data)
"""

R_FARM = """\
# 1. Fetch ----

path <- fetch(release)
# 110 MB unzipped.
member <- unzip(path, exdir = tempdir())
raw <- read.csv(member[1], fileEncoding = "windows-1252", colClasses = "character")

# 2. Prepare ----

data <- raw |>
  filter(State %in% states) |>
  transmute(
    # The key holds the state: FIAUSNTFI--P is series FIANTFI--P for the US.
    series = paste0(substr(artificialKey, 1, 3), substring(artificialKey, 6)),
    state = State,
    year = as.integer(Year),
    value = as.numeric(Amount),
    unit = gsub("^[[:space:]\\u00a0]+|[[:space:]\\u00a0]+$", "", unit_desc),
    price_index = as.numeric(na_if(ChainType_GDP_Deflator, ""))
  ) |>
  filter(series %in% wanted_series)
# ERS forecasts the years after the last one with figures for states, which are for the
# nation only.
last_estimate <- max(as.integer(raw$Year[raw$State != "US"]))
last <- if (!is.null(end_year)) {{
  end_year
}} else {{
  last_estimate + if (identical(states, "US")) 2 else 0
}}
first <- if (is.null(start_year)) last - earlier else start_year
data <- data |>
  filter(between(year, first, last)) |>
  mutate(forecast = year > last_estimate) |>
  arrange(series, state, desc(year))
if (constant_dollars) {{
  # In dollars of the year whose price index is 100. Ratios do not change.
  data <- data |>
    mutate(constant_dollars = if_else(
      grepl("$", unit, fixed = TRUE), round(value / price_index * 100, 1), value
    ))
}}
print(data)
"""

PYTHON_SECURITY = """\
# 1. Fetch ----

sheet = load_workbook(fetch(WORKBOOK), data_only=True)[SHEET]

# 2. Prepare ----

lines = list(sheet.iter_rows(values_only=True))
top = next(i for i, line in enumerate(lines) if line[0] == "Year")
# Some numbers are text with a no-break space.
rows = [
    [str(cell).strip() if cell is not None else None for cell in line]
    for line in lines[top + 1 :]
    if re.match(r"\\d{{4}}", str(line[0] or ""))
]
names = [" ".join(str(name).split()) for name in lines[top]]
data = pl.DataFrame(rows, schema=dict.fromkeys(names, pl.String), orient="row")
if STATES:
    # The nation is "U.S. total" in some periods and "U.S." in others.
    data = data.with_columns(pl.col("State").str.replace(r"^U\\.S\\..*", "US"))
    data = data.filter(pl.col("State").is_in(STATES))
print(data)
"""

R_SECURITY = """\
# 1. Fetch ----

path <- fetch(workbook)

# 2. Prepare ----

data <- read_excel(path, sheet = sheet, skip = 1, col_types = "text") |>
  filter(grepl("^[0-9]{{4}}", Year)) |>
  # Some numbers are text with a no-break space.
  mutate(across(everything(), \\(x) gsub("^[[:space:]\\u00a0]+|[[:space:]\\u00a0]+$", "", x)))
if (length(states) > 0) {{
  # The nation is "U.S. total" in some periods and "U.S." in others.
  data <- data |>
    mutate(State = sub("^U[.]S[.].*", "US", State)) |>
    filter(State %in% states)
}}
print(data)
"""


def _r(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, list):
        return "c(" + ", ".join(map(json.dumps, value)) + ")"
    return json.dumps(value)


def _write(
    tool: str,
    about: str,
    page: str,
    settings: dict[str, tuple[str, str, object]],
    bodies: tuple[str, str],
    python_imports: str,
    r_packages: list[str],
    notes: list[str],
) -> ReproductionCode:
    """`settings` gives each value its Python name and its R name."""
    header = (
        f"# {about}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: {constants.AGENCY} (no key)\n"
        "# Output: `data`, and the raw file in data/raw/\n"
    )
    python = PYTHON_START.format(
        header=header,
        imports=python_imports,
        page=json.dumps(page),
        settings="\n".join(
            f"{name} = {value!r}" for name, _, value in settings.values()
        ),
    )
    r = R_START.format(
        header=header,
        imports="\n".join(f"library({name})" for name in r_packages),
        page=json.dumps(page),
        settings="\n".join(
            f"{name} <- {_r(value)}" for _, name, value in settings.values()
        ),
    )
    packages = ["polars"] + (["openpyxl"] if "openpyxl" in python_imports else [])
    return ReproductionCode(
        tool=tool,
        source_url=page,
        scripts=[
            Script(
                language="python",
                code=python + bodies[0].format(),
                packages=packages,
            ),
            Script(
                language="r",
                code=r + bodies[1].format(),
                packages=r_packages,
            ),
        ],
        notes=[
            *notes,
            "ERS replaces the files, so a later run can give revised figures.",
            constants.LICENCE,
        ],
    )


CSV_IMPORTS = """\
import re
import urllib.request
from pathlib import Path

import polars as pl"""
YEARS_NOTE = "The scripts keep every year. Filter `history` for the years you need."


def _plain(text: str) -> str:
    """Fit for a comment, which a line break would end."""
    return " ".join(text.split())[:100]


@validate_call(config=ConfigDict(extra="forbid"))
def prices_scripts(
    items: list[str] | None = None,
    stage: Stage = "consumer",
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    check_years(start_year, end_year)
    return _write(
        "ers_get_food_prices",
        f"Food price changes and forecasts, {stage} prices",
        FOOD_PAGE,
        {
            "outlook": ("OUTLOOK", "outlook_file", OUTLOOK_FILES[stage]),
            "annual": ("ANNUAL", "annual_file", ANNUAL_FILES[stage]),
            "items": ("ITEMS", "items", items or []),
        },
        (PYTHON_CHOOSE + PYTHON_PRICES, R_CHOOSE + R_PRICES),
        CSV_IMPORTS,
        ["dplyr", "httr2"],
        ["Units: percent.", MEANING, FORECASTS, YEARS_NOTE],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def forecasts_scripts(
    item: str, year: int, stage: Stage = "consumer"
) -> ReproductionCode:
    return _write(
        "ers_get_food_price_forecasts",
        f"ERS forecasts of the {year} change in {stage} prices: {_plain(item)}",
        FOOD_PAGE,
        {
            "forecasts": ("FORECASTS", "forecasts_file", FORECAST_FILES[stage]),
            "items": ("ITEMS", "items", [item]),
            "year": ("YEAR", "wanted_year", year),
        },
        (PYTHON_CHOOSE + PYTHON_FORECASTS, R_CHOOSE + R_FORECASTS),
        CSV_IMPORTS,
        ["dplyr", "httr2"],
        [
            "Units: percent change in the average price of the year.",
            (
                "Forecasts dated before "
                f"{constants.FORECASTS_AS_PUBLISHED_SINCE} are what today's method would "
                "have given, not what ERS published then."
            ),
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def farm_scripts(
    series_ids: list[str],
    places: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    constant_dollars: bool = False,
) -> ReproductionCode:
    names = resolve_series(series_ids)
    codes = resolve_places(places or [NATION])
    check_years(start_year, end_year)
    return _write(
        "ers_get_farm_finances",
        f"Farm finances: {', '.join(names)}",
        FARM_PAGE,
        {
            "release": ("RELEASE", "release", FARM_FILES),
            "series": ("SERIES", "wanted_series", names),
            "states": ("STATES", "states", codes),
            "start": ("START_YEAR", "start_year", start_year),
            "end": ("END_YEAR", "end_year", end_year),
            # Every state at once is a ranking, which takes one year.
            "earlier": (
                "EARLIER",
                "earlier",
                0 if set(STATES.values()) <= set(codes) else DEFAULT_YEARS - 1,
            ),
            "constant": ("CONSTANT_DOLLARS", "constant_dollars", constant_dollars),
        },
        (PYTHON_FARM, R_FARM),
        CSV_IMPORTS.replace("request\n", "request\nimport zipfile\n"),
        ["dplyr", "httr2"],
        [
            "Units: each row has its own in the column `unit`.",
            "Dollars of each year, not adjusted for inflation.",
            "`forecast` marks the years that are ERS forecasts. Call them that.",
            (
                "With constant_dollars, the column of that name is adjusted with the "
                "price index ERS gives in its file."
            ),
        ],
    )


@validate_call(config=ConfigDict(extra="forbid"))
def security_scripts(
    places: list[str] | None = None,
    group: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    codes = resolve_places(places or [NATION])
    check_years(start_year, end_year)
    by_state = codes != ["US"]
    if by_state and group:
        raise InvalidInput("ERS has groups of households for the nation only.")
    states = codes if by_state else []
    sheet = "Food security by State" if by_state else "Food security all households"
    return _write(
        "ers_get_food_security",
        f"Food security: {', '.join(map(place_name, codes))}",
        SECURITY_PAGE,
        {
            "workbook": ("WORKBOOK", "workbook", SECURITY_FILE),
            "sheet": ("SHEET", "sheet", sheet),
            "states": ("STATES", "states", states),
        },
        (PYTHON_SECURITY, R_SECURITY),
        CSV_IMPORTS.replace("as pl", "as pl\nfrom openpyxl import load_workbook"),
        ["dplyr", "httr2", "readxl"],
        [
            "Units: percent of households, and thousands of households or people.",
            security.DEFINITION,
            security.ENDED,
            *(security.STATE_WARNINGS if by_state else [security.NO_MARGINS]),
            (
                "The scripts keep every year and group. Children are in the sheet "
                "'Child food security trends'."
            ),
        ],
    )
