"""Python and R scripts for the FDIC tools.

Each script makes the tool's own request, whose address is written into it, and repeats
the tool's calculation. States, dates and numbers pass the client's checks, and the
name of a county goes through json.dumps, whose strings are valid in Python and R.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.fdic import banks, constants, industry
from unitedstats.fdic.client import Request
from unitedstats.fdic.constants import Frequency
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

# 1. Fetch, keeping the raw reply ----

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)
request = urllib.request.Request(URL, headers={{"User-Agent": "unitedstats-script"}})
with urllib.request.urlopen(request, timeout=120) as response:
    raw = response.read()
(raw_dir / "fdic.json").write_bytes(raw)

# 2. Prepare. Amounts are in thousands of dollars ----

rows = [row["data"] for row in json.loads(raw)["data"]]
data = pl.DataFrame(rows, infer_schema_length=None)
{prepare}
print(data)
"""

R = """\
{header}
# 0. Setup ----

library(dplyr)
library(httr2)
library(jsonlite)

url <- "{url}"

# 1. Fetch, keeping the raw reply ----

dir.create("data/raw", recursive = TRUE, showWarnings = FALSE)
request(url) |>
  req_user_agent("unitedstats-script") |>
  req_perform(path = "data/raw/fdic.json")

# 2. Prepare. Amounts are in thousands of dollars ----

data <- as_tibble(fromJSON("data/raw/fdic.json")$data$data)
{prepare}
print(data)
"""


def _code(
    tool: str, title: str, request: Request, python: str, r: str, notes: list[str]
) -> ReproductionCode:
    header = (
        f"# {title}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        "# Source: Federal Deposit Insurance Corporation, BankFind Suite API,\n"
        f"# {request.dataset.title}\n"
        f"# {constants.PAGE}\n"
        "# Output: `data`, and the raw reply in data/raw/\n"
    )
    return ReproductionCode(
        tool=tool,
        source_url=request.url,
        scripts=[
            Script(
                language="python",
                code=PYTHON.format(
                    header=header, url=request.url, prepare=python.strip("\n")
                ),
                packages=["polars"],
            ),
            Script(
                language="r",
                code=R.format(header=header, url=request.url, prepare=r.strip("\n")),
                packages=["dplyr", "httr2", "jsonlite"],
            ),
        ],
        notes=[*notes, NEWER],
    )


THOUSANDS = f"Units: {constants.THOUSANDS}."
NEWER = "A later run can return other figures: FDIC adds periods and corrects some."


def _select(columns: dict[str, str]) -> tuple[str, str]:
    """Code that keeps FDIC's columns under the tool's names."""
    python = "\n".join(f'    {name}="{field}",' for name, field in columns.items())
    r = ",\n".join(f"    {name} = {field}" for name, field in columns.items())
    return f"data = data.select(\n{python}\n)", f"data <- data |>\n  select(\n{r}\n  )"


QUARTER_PY = """
# FDIC dates a quarter by its last day, such as 20260930.
data = data.with_columns(
    {name}=pl.format(
        "{{}}-Q{{}}",
        pl.col("{name}").str.head(4),
        pl.col("{name}").str.slice(4, 2).cast(pl.Int64) // 3,
    )
)
"""
QUARTER_R = """
# FDIC dates a quarter by its last day, such as 20260930.
data <- data |>
  mutate(
    {name} = paste0(
      substr({name}, 1, 4), "-Q", as.integer(substr({name}, 5, 6)) %/% 3
    )
  )
"""

UNINSURED_PY = """
# FDIC writes 0 for a bank that does not report its uninsured deposits.
data = data.with_columns(pl.col("uninsured_deposits").replace(0, None))
"""
UNINSURED_R = """
# FDIC writes 0 for a bank that does not report its uninsured deposits.
data <- mutate(data, uninsured_deposits = na_if(as.numeric(uninsured_deposits), 0))
"""

FINANCIALS = {
    "cert": "CERT", "name": "NAME", "quarter": "REPDTE", "assets": "ASSET",
    "deposits": "DEP", "domestic_deposits": "DEPDOM", "uninsured_deposits": "DEPUNA",
    "net_loans": "LNLSNET", "equity": "EQ", "net_income": "NETINCQ",
    "net_income_year_to_date": "NETINC", "return_on_assets": "ROAQ",
    "return_on_equity": "ROEQ", "net_interest_margin": "NIMYQ",
    "noncurrent_loan_rate": "NCLNLSR", "net_charge_off_rate": "NTLNLSQR",
    "cet1_ratio": "RBCT1CER", "offices": "OFFDOM", "employees": "NUMEMP",
}  # fmt: skip


@validate_call(config=STRICT)
def financials_scripts(
    certs: list[int], start: str | None = None, end: str | None = None
) -> ReproductionCode:
    request, _, recent = banks.resolve_financials(certs, start, end)
    python, r = _select(FINANCIALS)
    python += QUARTER_PY.format(name="quarter")
    r += QUARTER_R.format(name="quarter")
    python += UNINSURED_PY
    r += UNINSURED_R
    python += 'data = data.sort(["cert", "quarter"], descending=[False, True])'
    r += "data <- arrange(data, cert, desc(quarter))"
    if recent:
        python += (
            "\n# The newest quarters of each bank.\ndata = data.group_by("
            f'"cert", maintain_order=True).head({banks.DEFAULT_QUARTERS})'
        )
        r += (
            "\n# The newest quarters of each bank.\ndata <- "
            f"slice_head(data, n = {banks.DEFAULT_QUARTERS}, by = cert)"
        )
    return _code(
        "fdic_get_bank_financials",
        "Quarterly figures of US banks",
        request,
        python,
        r,
        [
            f"Units: {banks.FINANCIALS_UNITS}.",
            *banks.FINANCIALS_WARNINGS,
            "The rows are in the order of the certificate numbers.",
        ],
    )


INDUSTRY = {
    "period": "REPDTE", "institutions": "count", "assets": "sum_ASSET",
    "deposits": "sum_DEP", "domestic_deposits": "sum_DEPDOM",
    "net_loans": "sum_LNLSNET", "equity": "sum_EQ", "net_income": "sum_NETINCQ",
    "net_income_year_to_date": "sum_NETINC",
}  # fmt: skip
HISTORY = {
    "period": "YEAR", "institutions": "BANKS", "branches": "BRANCHES",
    "assets": "ASSET", "deposits": "DEP", "net_loans": "LNLSNET", "equity": "EQ",
    "net_income": "NETINC",
}  # fmt: skip
HISTORY_PY = """
# FDIC writes 0 for the amounts, and for the branches of 1934, that it does not have.
amounts = ["assets", "deposits", "net_loans", "equity", "net_income"]
data = data.with_columns(pl.col(amounts).replace(0, None)).with_columns(
    branches=pl.when(pl.col("period") != "1934").then("branches")
)
"""
HISTORY_R = """
# FDIC writes 0 for the amounts, and for the branches of 1934, that it does not have.
data <- data |>
  mutate(
    across(assets:net_income, \\(x) na_if(as.numeric(x), 0)),
    branches = if_else(period != "1934", branches, NA)
  )
"""


@validate_call(config=STRICT)
def industry_scripts(
    frequency: Frequency = "quarter",
    state: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    request, _ = industry.resolve_industry(frequency, state, start, end)
    if frequency == "quarter":
        python, r = _select(INDUSTRY)
        python += QUARTER_PY.format(name="period")
        r += QUARTER_R.format(name="period")
        title = "All FDIC-insured banks and savings institutions"
    else:
        python, r = _select(HISTORY)
        python, r = python + HISTORY_PY, r + HISTORY_R
        title = "FDIC-insured commercial banks"
    python += 'data = data.sort("period", descending=True)'
    r += "data <- arrange(data, desc(period))"
    if start is None and end is None:
        count = industry.DEFAULT_PERIODS[frequency]
        python += f".head({count})"
        r += f" |> head({count})"
    notes = [THOUSANDS, *industry.industry_warnings(frequency, state)]
    return _code("fdic_get_industry", title, request, python, r, notes)


FAILURES = {
    "name": "NAME", "cert": "CERT", "city": "CITY", "state": "PSTALP",
    "date": "FAILDATE", "kind": "RESTYPE", "assets": "QBFASSET", "deposits": "QBFDEP",
    "estimated_loss": "COST", "comments": "COMMENTS",
}  # fmt: skip
FAILURES_PY = """
# A loss of 0 with this comment is a figure FDIC has yet to give.
to_come = pl.col("comments").fill_null("").str.contains("LOSS_TO_COME", literal=True)
data = data.with_columns(
    estimated_loss=pl.when(~(to_come & (pl.col("estimated_loss") == 0))).then(
        "estimated_loss"
    )
).drop("comments")
data = data.with_columns(
    date=pl.col("date").str.to_date("%m/%d/%Y"), kind=pl.col("kind").str.to_lowercase()
).sort(["date", "name", "cert"], descending=[True, False, False])
""".replace("LOSS_TO_COME", constants.LOSS_TO_COME)
FAILURES_R = """
# A loss of 0 with this comment is a figure FDIC has yet to give.
to_come <- grepl("LOSS_TO_COME", coalesce(data$comments, ""), fixed = TRUE)
data$estimated_loss[to_come & coalesce(data$estimated_loss, 1) == 0] <- NA
data <- data |>
  select(-comments)
data <- data |>
  mutate(date = as.Date(date, "%m/%d/%Y"), kind = tolower(kind)) |>
  arrange(desc(date), name, coalesce(cert, 0))
""".replace("LOSS_TO_COME", constants.LOSS_TO_COME)


@validate_call(config=STRICT)
def failures_scripts(
    start_year: int | None = None,
    end_year: int | None = None,
    state: str | None = None,
    include_assistance: bool = False,
    limit: int = 25,
) -> ReproductionCode:
    request, first, last = industry.resolve_failures(
        start_year, end_year, state, include_assistance
    )
    python, r = _select(FAILURES)
    return _code(
        "fdic_get_failures",
        f"US bank failures, {first} to {last}",
        request,
        python + FAILURES_PY,
        r + FAILURES_R,
        [
            THOUSANDS,
            *industry.FAILURES_WARNINGS,
            (
                "The scripts keep every bank of the period: `limit` does not apply. "
                "Count the rows by year for the tool's yearly counts."
            ),
        ],
    )


DEPOSITS_PY = """
data = (
    data.group_by(cert="CERT")
    .agg(
        name=pl.col("NAMEFULL").first(),
        branches=pl.len(),
        deposits=pl.col("DEPSUMBR").sum(),
    )
    .with_columns(share=100 * pl.col("deposits") / pl.col("deposits").sum())
    .sort(["deposits", "cert"], descending=[True, False])
)
"""
DEPOSITS_R = """
data <- data |>
  summarise(
    name = first(NAMEFULL),
    branches = n(),
    deposits = sum(DEPSUMBR, na.rm = TRUE),
    .by = CERT
  ) |>
  rename(cert = CERT) |>
  mutate(share = 100 * deposits / sum(deposits)) |>
  arrange(desc(deposits), cert)
"""
COUNTY_PY = """
# '{shown}' as FDIC writes it, in any case and without the word County.
county = pl.col("CNTYNAMB").str.to_lowercase().str.replace_all(r"[()]", " ")
county = county.str.replace_all(r"\\s+", " ").str.strip_chars()
county = county.str.replace(r" (county|parish)$", "")
data = data.filter(county == {key})
"""
COUNTY_R = """
# '{shown}' as FDIC writes it, in any case and without the word County.
county <- gsub("[()]", " ", tolower(data$CNTYNAMB))
county <- trimws(gsub("\\\\s+", " ", county))
county <- sub(" (county|parish)$", "", county)
data <- filter(data, county == {key})
"""


@validate_call(config=STRICT)
def deposits_scripts(
    state: str,
    county: str | None = None,
    year: int | None = None,
    limit: int = 25,
) -> ReproductionCode:
    request, code, year = industry.resolve_deposits(state, year)
    areas = industry.connecticut_warnings(code, county, year)
    python, r = DEPOSITS_PY, DEPOSITS_R
    if county is not None:
        key = industry.county_key(county)
        # One line of plain text, so that it cannot leave the comment.
        shown = "".join(c for c in key if c.isalnum() or c in " -.'")
        python = COUNTY_PY.format(shown=shown, key=json.dumps(key)) + python
        r = COUNTY_R.format(shown=shown, key=json.dumps(key)) + r
    return _code(
        "fdic_get_local_deposits",
        f"Bank deposits by bank in {constants.STATES[code]}, June 30, {year}",
        request,
        python,
        r,
        [
            f"Units: {industry.DEPOSITS_UNITS}.",
            *industry.DEPOSITS_WARNINGS,
            *areas,
            "The scripts keep every bank: `limit` does not apply.",
        ],
    )
