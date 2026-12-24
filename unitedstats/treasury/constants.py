from typing import NamedTuple


class Dataset(NamedTuple):
    title: str
    endpoint: str
    # The dataset's page, for people.
    page: str
    fields: tuple[str, ...]
    # First period the API has, for error messages.
    since: str


BASE = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/"
_PAGES = "https://fiscaldata.treasury.gov/datasets/"
# The API refuses pages of 20,000 rows; 10,000 works (tried 2026-12-23).
PAGE_SIZE = 10_000
CACHE_SECONDS = 60 * 60
# fiscaldata.treasury.gov/about-us/, read 2026-12-23. The API needs no key, and the
# site's robots.txt allows every robot.
LICENCE = (
    "Free to copy, adapt, redistribute or otherwise use, for non-commercial and "
    "commercial purposes."
)

# Endpoints, fields and first periods were read from the API on 2026-12-23.
DEBT_DAILY = Dataset(
    "Debt to the Penny",
    "v2/accounting/od/debt_to_penny",
    _PAGES + "debt-to-the-penny/debt-to-the-penny",
    (
        "record_date",
        "debt_held_public_amt",
        "intragov_hold_amt",
        "tot_pub_debt_out_amt",
    ),
    "1993-04-01",
)
DEBT_YEARLY = Dataset(
    "Historical Debt Outstanding",
    "v2/accounting/od/debt_outstanding",
    _PAGES + "historical-debt-outstanding/historical-debt-outstanding",
    ("record_date", "debt_outstanding_amt"),
    "1789",
)
BUDGET = Dataset(
    "Monthly Treasury Statement, Table 1",
    "v1/accounting/mts/mts_table_1",
    _PAGES
    + "monthly-treasury-statement/summary-of-receipts-and-outlays-of-the-u-s-government",
    (
        "record_date",
        "src_line_nbr",
        "classification_desc",
        "record_type_cd",
        "sequence_number_cd",
        "current_month_gross_rcpt_amt",
        "current_month_gross_outly_amt",
        "current_month_dfct_sur_amt",
    ),
    "2013-10",
)
BREAKDOWN = Dataset(
    "Monthly Treasury Statement, Table 9",
    "v1/accounting/mts/mts_table_9",
    _PAGES
    + "monthly-treasury-statement/summary-of-receipts-and-outlays-of-the-u-s-government",
    (
        "record_date",
        "src_line_nbr",
        "classification_desc",
        "data_type_cd",
        "current_month_rcpt_outly_amt",
        "current_fytd_rcpt_outly_amt",
        "prior_fytd_rcpt_outly_amt",
    ),
    "2015-03",
)
RATES = Dataset(
    "Average Interest Rates on U.S. Treasury Securities",
    "v2/accounting/od/avg_interest_rates",
    _PAGES
    + "average-interest-rates-treasury-securities/average-interest-rates-on-u-s-treasury-securities",
    (
        "record_date",
        "src_line_nbr",
        "security_type_desc",
        "security_desc",
        "avg_interest_rate_amt",
    ),
    "2001-01",
)
INTEREST = Dataset(
    "Interest Expense on the Public Debt Outstanding",
    "v2/accounting/od/interest_expense",
    _PAGES
    + "interest-expense-debt-outstanding/interest-expense-on-the-public-debt-outstanding",
    (
        "record_date",
        "src_line_nbr",
        "expense_catg_desc",
        "month_expense_amt",
        "fytd_expense_amt",
    ),
    "2010-05",
)
PUBLIC_ISSUES = "INTEREST EXPENSE ON PUBLIC ISSUES"
GOVERNMENT_ACCOUNTS = "INTEREST EXPENSE ON GOVT ACCOUNT SERIES"
