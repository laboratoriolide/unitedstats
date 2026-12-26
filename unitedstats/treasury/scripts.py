"""Python and R scripts for the Treasury tools.

Each script makes the tool's own request, whose address is written into it, and repeats
the tool's calculation. Dates pass the client's checks and are the only text of the
caller in the address; names of categories and securities go through json.dumps, whose
strings are valid in Python and R.
"""

import json
from datetime import UTC, datetime

from pydantic import ConfigDict, validate_call

from unitedstats.reproduce.schemas import ReproductionCode, Script
from unitedstats.treasury import budget, debt, interest
from unitedstats.treasury.client import DEFAULT_PERIODS, Request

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
(raw_dir / "treasury.json").write_bytes(raw)

# 2. Prepare ----

# Every value arrives as text, and a missing one as the word "null".
data = pl.DataFrame(json.loads(raw)["data"], infer_schema_length=None)
data = data.with_columns(pl.all().cast(pl.String).replace("null", None))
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
  req_perform(path = "data/raw/treasury.json")

# 2. Prepare ----

# Every value arrives as text, and a missing one as the word "null".
data <- fromJSON("data/raw/treasury.json")$data |>
  as_tibble() |>
  mutate(across(everything(), \\(x) na_if(as.character(x), "null")))
{prepare}
print(data)
"""


def _code(
    tool: str, title: str, request: Request, python: str, r: str, notes: list[str]
) -> ReproductionCode:
    header = (
        f"# {title}\n"
        f"# Written by UnitedStats ({tool}) on {datetime.now(UTC):%Y-%m-%d}\n"
        f"# Source: U.S. Department of the Treasury, {request.dataset.title}\n"
        f"# {request.dataset.page}\n"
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
        notes=notes,
    )


def _keep(start: str | None, end: str | None) -> tuple[str, str]:
    """Code that keeps the periods the tool returns, newest first."""
    python = 'data = data.sort("period", descending=True)'
    r = "data <- arrange(data, desc(period))"
    if start is None and end is None:
        return (
            f"{python}.head({DEFAULT_PERIODS})",
            f"{r} |> head({DEFAULT_PERIODS})",
        )
    for sign, bound in ((">=", start), ("<=", end)):
        if bound:
            python += f'.filter(pl.col("period") {sign} "{bound}")'
            r += f' |> filter(period {sign} "{bound}")'
    return python, r


DOLLARS = "Units: U.S. dollars."
NEWER = "A later run can return other figures: Treasury adds periods and revises some."
FISCAL = (
    "`period` is the fiscal year, from October to September of the year it names. Until "
    "FY1976 it ended on June 30."
)

DEBT_PY = """
data = data.select(
    period=pl.col("record_date"){cut},
    date=pl.col("record_date"),
    total=pl.col("tot_pub_debt_out_amt").cast(pl.Float64),
    held_by_public=pl.col("debt_held_public_amt").cast(pl.Float64),
    intragovernmental=pl.col("intragov_hold_amt").cast(pl.Float64),
)
# Treasury writes 0 for the two parts on dates where it only has the total.
data = data.with_columns(
    pl.when(pl.col("held_by_public") != 0).then(pl.col(name)).alias(name)
    for name in ["intragovernmental", "held_by_public"]
)
"""
DEBT_R = """
data <- data |>
  transmute(
    period = {period},
    date = record_date,
    total = as.numeric(tot_pub_debt_out_amt),
    held_by_public = as.numeric(debt_held_public_amt),
    intragovernmental = as.numeric(intragov_hold_amt)
  ) |>
  # Treasury writes 0 for the two parts on dates where it only has the total.
  mutate(
    intragovernmental = if_else(held_by_public != 0, intragovernmental, NA),
    held_by_public = na_if(held_by_public, 0)
  )
"""
MONTH_END_PY = """
# Keep the last day of each month, and drop the newest month, which may not be over.
data = data.sort("date").unique("period", keep="last", maintain_order=True)
data = data.filter(pl.col("period") < pl.col("period").max())
"""
MONTH_END_R = """
# Keep the last day of each month, and drop the newest month, which may not be over.
data <- data |>
  slice_max(date, n = 1, by = period) |>
  filter(period < max(period))
"""
DEBT_YEAR_PY = """
# Until 1842 the fiscal year ended on December 31, and the debt is dated a day later.
year = pl.col("record_date").str.head(4).cast(pl.Int64)
data = data.select(
    period=(year - pl.col("record_date").str.ends_with("-01-01")).cast(pl.String),
    date=pl.col("record_date"),
    total=pl.col("debt_outstanding_amt").cast(pl.Float64),
)
"""
DEBT_YEAR_R = """
# Until 1842 the fiscal year ended on December 31, and the debt is dated a day later.
data <- data |>
  transmute(
    period = as.character(
      as.integer(substr(record_date, 1, 4)) - endsWith(record_date, "-01-01")
    ),
    date = record_date,
    total = as.numeric(debt_outstanding_amt)
  )
"""


@validate_call(config=STRICT)
def debt_scripts(
    frequency: debt.Frequency = "day",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    request, start, end = debt.resolve(frequency, start, end)
    keep_py, keep_r = _keep(start, end)
    if frequency == "fiscal_year":
        python, r = DEBT_YEAR_PY, DEBT_YEAR_R
    elif frequency == "day":
        python = DEBT_PY.format(cut="")
        r = DEBT_R.format(period="record_date")
    else:
        python = DEBT_PY.format(cut=".str.head(7)") + MONTH_END_PY
        r = DEBT_R.format(period="substr(record_date, 1, 7)") + MONTH_END_R
    notes = [DOLLARS, *debt.debt_warnings(frequency), NEWER]
    if frequency == "fiscal_year":
        notes.append(FISCAL)
    return _code(
        "treasury_get_debt",
        "U.S. national debt",
        request,
        python + "\n" + keep_py,
        r + "\n" + keep_r,
        notes,
    )


BUDGET_PY = """
# A statement prints two fiscal years: lines "1.x" are the year before its own.
year = pl.col("record_date").str.head(4).cast(pl.Int64)
printed = pl.col("record_date").str.slice(5, 2).cast(pl.Int64)
before = pl.col("sequence_number_cd").str.starts_with("1.")
data = data.with_columns(fiscal_year=year + (printed >= 10) - before)
{lines}
# Of the statements that print a period, keep the newest.
data = data.sort("record_date").unique("period", keep="last", maintain_order=True)
data = data.select(
    "period",
    receipts=pl.col("current_month_gross_rcpt_amt").cast(pl.Float64),
    outlays=pl.col("current_month_gross_outly_amt").cast(pl.Float64),
    deficit=pl.col("current_month_dfct_sur_amt").cast(pl.Float64),
    statement=pl.col("record_date").str.head(7),
)
"""
BUDGET_MONTH_PY = """\
months = "January February March April May June July August September October November December"
number = {name: i for i, name in enumerate(months.split(), start=1)}
data = data.filter(pl.col("classification_desc").is_in(list(number)))
month = pl.col("classification_desc").replace_strict(number, return_dtype=pl.Int64)
data = data.with_columns(
    period=pl.format(
        "{}-{}",
        pl.col("fiscal_year") - (month >= 10),
        month.cast(pl.String).str.zfill(2),
    )
)
"""
BUDGET_YEAR_PY = """\
data = data.filter(pl.col("classification_desc") == "Year-to-Date")
data = data.with_columns(period=pl.col("fiscal_year").cast(pl.String))
"""
BUDGET_R = """
# A statement prints two fiscal years: lines "1.x" are the year before its own.
data <- data |>
  mutate(
    fiscal_year = as.integer(substr(record_date, 1, 4)) +
      (as.integer(substr(record_date, 6, 7)) >= 10) -
      startsWith(sequence_number_cd, "1.")
  )
{lines}
# Of the statements that print a period, keep the newest.
data <- data |>
  slice_max(record_date, n = 1, by = period) |>
  transmute(
    period,
    receipts = as.numeric(current_month_gross_rcpt_amt),
    outlays = as.numeric(current_month_gross_outly_amt),
    deficit = as.numeric(current_month_dfct_sur_amt),
    statement = substr(record_date, 1, 7)
  )
"""
BUDGET_MONTH_R = """\
data <- data |>
  mutate(month = match(classification_desc, month.name)) |>
  filter(!is.na(month)) |>
  mutate(period = sprintf("%d-%02d", as.integer(fiscal_year - (month >= 10)), month))
"""
BUDGET_YEAR_R = """\
data <- data |>
  filter(classification_desc == "Year-to-Date") |>
  mutate(period = as.character(fiscal_year))
"""


@validate_call(config=STRICT)
def budget_scripts(
    frequency: budget.Frequency = "fiscal_year",
    start: str | None = None,
    end: str | None = None,
    statement: str | None = None,
) -> ReproductionCode:
    request, start, end = budget.resolve_budget(frequency, start, end, statement)
    keep_py, keep_r = _keep(start, end)
    monthly = frequency == "month"
    notes = [DOLLARS, budget.NOMINAL, budget.statement_warning(statement), NEWER]
    if not monthly:
        notes += [
            FISCAL,
            "The newest fiscal year may not be over: `statement` is its last month.",
        ]
    return _code(
        "treasury_get_budget",
        "U.S. federal receipts, outlays and deficit",
        request,
        BUDGET_PY.format(lines=BUDGET_MONTH_PY if monthly else BUDGET_YEAR_PY)
        + "\n"
        + keep_py,
        BUDGET_R.format(lines=BUDGET_MONTH_R if monthly else BUDGET_YEAR_R)
        + "\n"
        + keep_r,
        notes,
    )


NEWEST_PY = """
data = data.filter(pl.col("record_date") == pl.col("record_date").max())
"""
NEWEST_R = """
data <- filter(data, record_date == max(record_date))
"""
BREAKDOWN_PY = """
# Lines of type "S" are headings. Each figure belongs to the side of the last one above.
sides = {"Receipts": "receipts", "Net Outlays": "outlays"}
data = (
    data.with_columns(pl.col("src_line_nbr").cast(pl.Int64))
    .sort(["record_date", "src_line_nbr"], descending=[True, False])
    .with_columns(
        side=pl.col("classification_desc")
        .replace_strict(sides, default=None, return_dtype=pl.String)
        .forward_fill()
    )
    .filter(pl.col("data_type_cd") != "S")
    .select(
        month=pl.col("record_date").str.head(7),
        side="side",
        category="classification_desc",
        month_amount=pl.col("current_month_rcpt_outly_amt").cast(pl.Float64),
        fiscal_year_to_date=pl.col("current_fytd_rcpt_outly_amt").cast(pl.Float64),
        prior_year_to_date=pl.col("prior_fytd_rcpt_outly_amt").cast(pl.Float64),
    )
)
"""
BREAKDOWN_R = """
# Lines of type "S" are headings. Receipts come first, then "Net Outlays".
data <- data |>
  arrange(desc(record_date), as.integer(src_line_nbr)) |>
  mutate(
    side = if_else(
      cumsum(classification_desc == "Net Outlays") > 0, "outlays", "receipts"
    ),
    .by = record_date
  ) |>
  filter(data_type_cd != "S") |>
  transmute(
    month = substr(record_date, 1, 7),
    side,
    category = classification_desc,
    month_amount = as.numeric(current_month_rcpt_outly_amt),
    fiscal_year_to_date = as.numeric(current_fytd_rcpt_outly_amt),
    prior_year_to_date = as.numeric(prior_fytd_rcpt_outly_amt)
  )
"""


@validate_call(config=STRICT)
def breakdown_scripts(
    months: list[str] | None = None, categories: list[str] | None = None
) -> ReproductionCode:
    python, r = BREAKDOWN_PY, BREAKDOWN_R
    if months is None:
        python, r = NEWEST_PY + python, NEWEST_R + r
    if categories is not None:
        names = ", ".join(json.dumps(c.strip().lower()) for c in categories)
        python += f'data = data.filter(pl.col("category").str.to_lowercase().is_in([{names}]))'
        r += f"data <- filter(data, tolower(category) %in% c({names}))"
    return _code(
        "treasury_get_budget_breakdown",
        "U.S. federal receipts by source and outlays by function",
        budget.resolve_breakdown(months),
        python,
        r,
        [
            DOLLARS,
            budget.NOMINAL,
            budget.NET_OUTLAYS,
            budget.AS_PUBLISHED,
            NEWER,
            "`fiscal_year_to_date` adds up the months since October.",
        ],
    )


RATES_PY = """
data = (
    data.with_columns(pl.col("src_line_nbr").cast(pl.Int64))
    .sort(["record_date", "src_line_nbr"], descending=[True, False])
    .select(
        month=pl.col("record_date").str.head(7),
        security_type="security_type_desc",
        security="security_desc",
        rate=pl.col("avg_interest_rate_amt").cast(pl.Float64),
    )
)
"""
RATES_R = """
data <- data |>
  arrange(desc(record_date), as.integer(src_line_nbr)) |>
  transmute(
    month = substr(record_date, 1, 7),
    security_type = security_type_desc,
    security = security_desc,
    rate = as.numeric(avg_interest_rate_amt)
  )
"""


@validate_call(config=STRICT)
def rates_scripts(
    start: str | None = None, end: str | None = None, security: str | None = None
) -> ReproductionCode:
    python, r = RATES_PY, RATES_R
    if start is None and end is None:
        python, r = NEWEST_PY + python, NEWEST_R + r
    if security is not None:
        text = json.dumps(security.strip().lower())
        python += (
            'data = data.filter(pl.col("security").str.to_lowercase()'
            f".str.contains({text}, literal=True))"
        )
        r += f"data <- filter(data, grepl({text}, tolower(security), fixed = TRUE))"
    return _code(
        "treasury_get_interest_rates",
        "Average interest rates on the U.S. national debt, percent per year",
        interest.resolve_rates(start, end),
        python,
        r,
        ["Units: percent per year.", *interest.RATE_WARNINGS, NEWER],
    )


INTEREST_PY = """
data = (
    data.group_by("record_date")
    .agg(
        total=pl.col("{amount}").cast(pl.Float64).sum().round(2),
        public_issues=pl.col("{amount}")
        .cast(pl.Float64)
        .filter(pl.col("expense_catg_desc") == "INTEREST EXPENSE ON PUBLIC ISSUES")
        .sum()
        .round(2),
    )
    .with_columns(
        government_accounts=(pl.col("total") - pl.col("public_issues")).round(2)
    )
    .sort("record_date")
)
{period}
data = data.select("period", "total", "public_issues", "government_accounts")
"""
INTEREST_MONTH_PY = """\
data = data.with_columns(period=pl.col("record_date").str.head(7))"""
INTEREST_YEAR_PY = """\
# The last month of each fiscal year holds the sum of the year.
year = pl.col("record_date").str.head(4).cast(pl.Int64)
starts = pl.col("record_date").str.slice(5, 2).cast(pl.Int64) >= 10
data = data.with_columns(period=(year + starts).cast(pl.String))
data = data.unique("period", keep="last", maintain_order=True)"""
INTEREST_R = """
data <- data |>
  mutate(amount = as.numeric({amount})) |>
  summarise(
    total = round(sum(amount), 2),
    public_issues = round(
      sum(amount[expense_catg_desc == "INTEREST EXPENSE ON PUBLIC ISSUES"]), 2
    ),
    government_accounts = round(total - public_issues, 2),
    .by = record_date
  )
{period}
data <- select(data, period, total, public_issues, government_accounts)
"""
INTEREST_MONTH_R = """\
data <- mutate(data, period = substr(record_date, 1, 7))"""
INTEREST_YEAR_R = """\
# The last month of each fiscal year holds the sum of the year.
data <- data |>
  mutate(
    period = as.character(
      as.integer(substr(record_date, 1, 4)) +
        (as.integer(substr(record_date, 6, 7)) >= 10)
    )
  ) |>
  slice_max(record_date, n = 1, by = period)"""


@validate_call(config=STRICT)
def interest_scripts(
    frequency: interest.Frequency = "fiscal_year",
    start: str | None = None,
    end: str | None = None,
) -> ReproductionCode:
    request, start, end = interest.resolve_interest(frequency, start, end)
    keep_py, keep_r = _keep(start, end)
    monthly = frequency == "month"
    amount = "month_expense_amt" if monthly else "fytd_expense_amt"
    notes = [DOLLARS, *interest.INTEREST_WARNINGS, NEWER]
    if not monthly:
        notes += [FISCAL, "The newest year may not be over."]
    return _code(
        "treasury_get_interest_expense",
        "Interest expense on the U.S. national debt",
        request,
        INTEREST_PY.format(
            amount=amount, period=INTEREST_MONTH_PY if monthly else INTEREST_YEAR_PY
        )
        + "\n"
        + keep_py,
        INTEREST_R.format(
            amount=amount, period=INTEREST_MONTH_R if monthly else INTEREST_YEAR_R
        )
        + "\n"
        + keep_r,
        notes,
    )
