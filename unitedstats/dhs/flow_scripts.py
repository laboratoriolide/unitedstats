"""Python and R scripts for the tools on refugees, asylum, removals and returns.

As in scripts.py, they return every nationality, so no text from the caller reaches the
code: only years and fixed choices.
"""

import json

from pydantic import ConfigDict, validate_call

from unitedstats.dhs import countries, flow_tables, flows
from unitedstats.dhs.encounters import Frequency
from unitedstats.dhs.flow_tables import METRICS_PAGE, REMOVALS_EDITION, SHEETS, Group
from unitedstats.dhs.flows import Protection
from unitedstats.dhs.scripts import EVERY, _header
from unitedstats.reproduce.schemas import ReproductionCode, Script

STRICT = ConfigDict(extra="forbid")

PYTHON_START = """\
{header}
# 0. Setup ----

{imports}
import polars as pl

START, END = {start}, {end}  # fiscal years; None takes the newest ones
folder = Path("data/raw")
folder.mkdir(parents=True, exist_ok=True)
parts = []


def fetch(url, name):
    request = urllib.request.Request(url, headers={{"User-Agent": "unitedstats-script"}})
    with urllib.request.urlopen(request, timeout=300) as response:
        (folder / name).write_bytes(response.read())
    return folder / name


def number(name):
    return pl.col(name).str.replace_all(",", "").cast(pl.Int64, strict=False)

"""
PYTHON_PAGES = """
# Yearbook: fetch the pages and take the tables ----

# The table by year has a column for each kind; the others are by nationality.
KINDS = {columns}
PAGES = {pages}


def table(url, heading):
    page = fetch(url, "_".join(url.split("/")[-2:]) + ".html").read_text("utf-8")
    for found in re.findall(r"<table.*?</table>", page, re.S):
        rows = [
            [
                # Without the mark of a footnote, as in "Unknown[2]".
                re.sub(r"\\[\\d+\\]$", "", " ".join(unescape(cell).split()))
                for cell in (
                    re.sub(r"<[^>]+>", "", c)
                    for c in re.findall(r"<t[dh]\\b[^>]*>(.*?)</t[dh]>", row, re.S)
                )
            ]
            for row in re.findall(r"<tr.*?</tr>", found, re.S)
        ]
        # The first one: the table of removals has two more, by criminal record.
        if rows[0][0] == heading:
            return pl.DataFrame(rows[1:], schema=rows[0], orient="row")
    raise ValueError(f"No table by {{heading}} on {{url}}")


totals = table("{by_year}", "Year")
for column, kind in KINDS.items():
    parts.append(
        totals.select(
            nationality=pl.lit("Total"),
            fiscal_year=pl.col("Year").cast(pl.Int64),
            period="FY" + pl.col("Year"),
            kind=pl.lit(kind),
            count=number(column),
            source=pl.lit("yearbook"),
        )
    )
for kind, url in PAGES.items():
    parts.append(
        table(url, "Country of nationality")
        .unpivot(index="Country of nationality", variable_name="year")
        .filter(pl.col("Country of nationality") != "Total")
        .select(
            nationality="Country of nationality",
            fiscal_year=pl.col("year").cast(pl.Int64),
            period="FY" + pl.col("year"),
            kind=pl.lit(kind),
            count=number("value"),
            source=pl.lit("yearbook"),
        )
    )
"""
PYTHON_WORKBOOK = """
# Key metrics: find the newest workbook and take its sheets ----

PAGE = "{page}"
LINK = '{link}'
NAME = "{name}"
files = []
for link in re.findall(LINK, fetch(PAGE, "key_metrics.html").read_text("utf-8")):
    url = urljoin(PAGE, link)
    name = re.fullmatch(NAME, url.rsplit("/", 1)[1])
    if name is None:
        raise ValueError(f"Unexpected name: {{url}}")
    year, month, version = (int(part or 0) for part in name.groups())
    files.append((year, (month + 2) % 12, version, url))  # October comes first
newest = max(files)[-1]
book = load_workbook(fetch(newest, newest.rsplit("/", 1)[1]), data_only=True)
TYPES = {types}
rows = []
for name in {sheets}:
    head, *values = book[name].iter_rows(values_only=True)
    head = [" ".join(cell.split()) for cell in head]
    for cells in values:
        row = dict(zip(head, cells))
        year = row["Fiscal Year"]
        # "01 October" is the first month of the fiscal year.
        place = int(row.get("Month", "00")[:2])
        month = f"{{year - (place < 4)}}-{{(place + 8) % 12 + 1:02d}}"
        # Without a type every kind is together, and without a country everyone is.
        kind = row.get("Repatriation Type")
        rows.append(
            (
                row.get("Citizenship", "Total"),
                year,
                month if place else f"FY{{year}}",
                TYPES[kind] if kind else "all_repatriations",
                row["Quantity"],
                "key metrics",
            )
        )
schema = ["nationality", "fiscal_year", "period", "kind", "count", "source"]
metrics = pl.DataFrame(rows, schema=schema, orient="row", infer_schema_length=None)
parts.append(metrics{keep})
"""
PYTHON_END = """
# Keep the years asked for ----

data = pl.concat(parts)
newest_year = data["fiscal_year"].max()
last = END or newest_year
first = START or min(last, newest_year) - {span}
data = (
    data.filter(pl.col("fiscal_year").is_between(first, last))
    .drop_nulls("count")
    .drop("fiscal_year")
    .sort("nationality", "period", "kind")
)
print(data)
"""

R_START = """\
{header}
# 0. Setup ----

{libraries}

start <- {start} # fiscal years; NULL takes the newest ones
end <- {end}
dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
parts <- list()

fetch <- function(url, name) {{
  path <- file.path("data/raw", name)
  request(url) |>
    req_user_agent("unitedstats-script") |>
    req_perform(path = path)
  path
}}

number <- function(text) suppressWarnings(as.integer(gsub(",", "", text)))

"""
R_PAGES = """
# Yearbook: fetch the pages and take the tables ----

# The table by year has a column for each kind; the others are by nationality.
kinds <- {columns}
pages <- {pages}

read_table <- function(url, heading) {{
  name <- paste0(basename(dirname(url)), "_", basename(url), ".html")
  tables <- xml_find_all(read_html(fetch(url, name), encoding = "UTF-8"), "//table")
  first <- vapply(tables, \\(t) xml_text(xml_find_first(t, ".//th"), trim = TRUE), "")
  # The first one: the table of removals has two more, by criminal record.
  rows <- xml_find_all(tables[[which(first == heading)[1]]], ".//tr")
  # Without the mark of a footnote, as in "Unknown[2]".
  lapply(rows, \\(row) {{
    cells <- xml_text(xml_find_all(row, "./td|./th"), trim = TRUE)
    trimws(sub("[[][0-9]+[]]$", "", cells))
  }})
}}

rows <- read_table("{by_year}", "Year")
for (column in names(kinds)) {{
  place <- match(column, rows[[1]])
  years <- vapply(rows[-1], \\(row) row[1], "")
  parts[[length(parts) + 1]] <- data.frame(
    nationality = "Total",
    fiscal_year = as.integer(years),
    period = paste0("FY", years),
    kind = kinds[[column]],
    count = number(vapply(rows[-1], \\(row) row[place], "")),
    source = "yearbook"
  )
}}
for (kind in names(pages)) {{
  rows <- read_table(pages[[kind]], "Country of nationality")
  parts[[length(parts) + 1]] <- bind_rows(lapply(rows[-1], \\(row) {{
    data.frame(
      nationality = row[1],
      fiscal_year = as.integer(rows[[1]][-1]),
      period = paste0("FY", rows[[1]][-1]),
      kind = kind,
      count = number(row[-1]),
      source = "yearbook"
    )
  }})) |>
    filter(nationality != "Total")
}}
"""
R_WORKBOOK = """
# Key metrics: find the newest workbook and take its sheets ----

page <- "{page}"
link <- '{link}'
name <- "{name}"
html <- paste(readLines(fetch(page, "key_metrics.html"), warn = FALSE), collapse = " ")
links <- regmatches(html, gregexpr(link, html, perl = TRUE))[[1]]
links <- url_absolute(sub(link, "\\\\1", links, perl = TRUE), page)
if (!all(grepl(paste0("^", name, "$"), basename(links), perl = TRUE))) {{
  stop("Unexpected name of a workbook")
}}
part <- function(n) {{
  text <- sub(name, paste0("\\\\", n), basename(links), perl = TRUE)
  coalesce(suppressWarnings(as.integer(text)), 0L)
}}
# October comes first in the fiscal year.
newest <- links[order(part(1), (part(2) + 2) %% 12, part(3), decreasing = TRUE)[1]]
path <- fetch(newest, basename(newest))
types <- {types}
for (sheet in {sheets}) {{
  rows <- read_excel(path, sheet = sheet)
  names(rows) <- gsub("[[:space:]]+", " ", names(rows))
  year <- as.integer(rows[["Fiscal Year"]])
  period <- paste0("FY", year)
  if ("Month" %in% names(rows)) {{
    # "01 October" is the first month of the fiscal year.
    place <- as.integer(substr(rows[["Month"]], 1, 2))
    period <- sprintf("%d-%02d", year - (place < 4), as.integer((place + 8) %% 12 + 1))
  }}
  # Without a type every kind is together, and without a country everyone is.
  kind <- "all_repatriations"
  if ("Repatriation Type" %in% names(rows)) {{
    kind <- unlist(types)[rows[["Repatriation Type"]]]
  }}
  nationality <- "Total"
  if ("Citizenship" %in% names(rows)) nationality <- rows[["Citizenship"]]
  parts[[length(parts) + 1]] <- data.frame(
    nationality = nationality,
    fiscal_year = year,
    period = period,
    kind = kind,
    count = as.integer(rows[["Quantity"]]),
    source = "key metrics"
  ){keep}
}}
"""
R_END = """
# Keep the years asked for ----

data <- bind_rows(parts)
newest_year <- max(data$fiscal_year)
last <- if (is.null(end)) newest_year else end
first <- if (is.null(start)) min(last, newest_year) - {span} else start
data <- data |>
  filter(between(fiscal_year, first, last), !is.na(count)) |>
  select(-fiscal_year) |>
  arrange(nationality, period, kind)
rownames(data) <- NULL
print(data)
"""


def _python(value: dict[str, str]) -> str:
    lines = "".join(
        f"    {json.dumps(k)}: {json.dumps(v)},\n" for k, v in value.items()
    )
    return f"{{\n{lines}}}"


def _r(value: dict[str, str]) -> str:
    lines = ",\n".join(f'  "{k}" = {json.dumps(v)}' for k, v in value.items())
    return f"list(\n{lines}\n)"


def _scripts(
    tool: str,
    group: Group,
    title: str,
    years: tuple[int | None, int | None],
    span: int,
    notes: list[str],
    pages: bool = True,
    workbook: str = "",
) -> ReproductionCode:
    """`workbook` says which of its sheets to take: 'Annual', 'Monthly' or none."""
    source = group.by_year.url if pages else METRICS_PAGE
    header = _header(f"DHS: {title}", tool, source)
    imports = ["import re", "import urllib.request"]
    imports += ["from html import unescape"] if pages else []
    imports += ["from pathlib import Path"]
    imports += ["from urllib.parse import urljoin"] if workbook else []
    # Imports of installed packages go after polars.
    more = "from openpyxl import load_workbook\n" if workbook else ""
    packages = ["dplyr", "httr2", *(["readxl"] if workbook else []), "xml2"]
    first, last = years
    python = PYTHON_START.format(
        header=header, imports="\n".join(imports) + "\n", start=first, end=last
    ).replace("import polars as pl\n", f"import polars as pl\n{more}")
    r = R_START.format(
        header=header,
        libraries="\n".join(f"library({name})" for name in packages),
        start=first or "NULL",
        end=last or "NULL",
    )
    if pages:
        urls = {kind: table.url for kind, table in group.by_nationality.items()}
        by_year = group.by_year.url
        python += PYTHON_PAGES.format(
            columns=_python(group.columns), pages=_python(urls), by_year=by_year
        )
        r += R_PAGES.format(columns=_r(group.columns), pages=_r(urls), by_year=by_year)
    if workbook:
        shared = {
            "page": METRICS_PAGE,
            "link": flow_tables.LINK,
            "name": flow_tables.NAME,
        }
        names = ",\n".join(f'    "{workbook} {sheet}"' for sheet in SHEETS)
        # By year, only the ones that the yearbook does not have.
        python += PYTHON_WORKBOOK.format(
            **shared,
            types=_python(flow_tables.TYPES),
            sheets=f"(\n{names},\n)",
            keep=f'.filter(pl.col("fiscal_year") > {REMOVALS_EDITION})'
            if pages
            else "",
        )
        r += R_WORKBOOK.format(
            **shared,
            types=_r(flow_tables.TYPES),
            sheets=f"c(\n{names}\n  )",
            keep=f" |>\n    filter(fiscal_year > {REMOVALS_EDITION})" if pages else "",
        )
    return ReproductionCode(
        tool=tool,
        source_url=source,
        scripts=[
            Script(
                language="python",
                code=python + PYTHON_END.format(span=span - 1),
                packages=["polars", *(["openpyxl"] if workbook else [])],
            ),
            Script(
                language="r", code=r + R_END.format(span=span - 1), packages=packages
            ),
        ],
        notes=[*notes, f"{EVERY} Regions are left out, and so are missing counts."],
    )


@validate_call(config=STRICT)
def protection_scripts(
    kind: Protection,
    nationalities: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    countries.check(nationalities)
    group = flows.PROTECTION[kind]
    notes = [f"{k}: {flows.DEFINITIONS[k]}" for k in flows.DEFINED[kind]]
    if kind == "asylum":
        notes.append("The scripts leave asylum_grants of one nationality to add up.")
    return _scripts(
        "dhs_get_refugees_and_asylum",
        group,
        group.by_year.title,
        (start_year, end_year),
        flows.DEFAULT_YEARS,
        ["Units: people.", *notes, *flows.warnings(kind)],
    )


@validate_call(config=STRICT)
def removals_scripts(
    nationalities: list[str] | None = None,
    frequency: Frequency = "fiscal_year",
    start_year: int | None = None,
    end_year: int | None = None,
) -> ReproductionCode:
    countries.check(nationalities)
    yearly = frequency == "fiscal_year"
    notes = [f"{k}: {flows.DEFINITIONS[k]}" for k in flows.DEFINED["removals"]]
    return _scripts(
        "dhs_get_removals_and_returns",
        flow_tables.REMOVALS,
        "removals, returns and expulsions",
        (start_year, end_year),
        flows.DEFAULT_YEARS if yearly else flows.DEFAULT_MONTHLY_YEARS,
        [
            "Units: removals, returns and expulsions.",
            *notes,
            *flows.warnings("removals"),
            flows.PRELIMINARY,
            (
                "They do not match the yearbook, and their newest fiscal year can be "
                "incomplete."
            ),
        ],
        pages=yearly,
        workbook="Annual" if yearly else "Monthly",
    )
