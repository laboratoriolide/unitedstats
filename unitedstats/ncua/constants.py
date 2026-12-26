"""Pages, terms and names of NCUA's Call Report files, read on 2026-12-25."""

from typing import Literal

SITE = "https://ncua.gov"
PAGE = f"{SITE}/analysis/credit-union-corporate-call-report-data/quarterly-data"
AGENCY = "National Credit Union Administration"
# No key is needed, and robots.txt allows the page and files.
# The site states no terms for its data. NCUA's inventory, ncua.gov/data.json, gives
# this licence for the Call Report files.
LICENCE = (
    "U.S. government work, in the public domain in the United States "
    "(https://www.usa.gov/government-works, as listed in https://ncua.gov/data.json)."
)
PAGE_SECONDS = 6 * 60 * 60
# NCUA calls the files final, and they stay as they are after the release.
FILE_SECONDS = 24 * 60 * 60

# The links are call-report-data-2026-09.zip, QCR201412.zip and 5300Data0613Final.zip.
LINK = r'(/files/[^"]*/(?:call-report-data-|QCR|5300Data)[^"/]*\.zip)"'

# The files go back to 1994. Earlier ones were not compared with NCUA's summaries.
FIRST_YEAR = 2008
FIRST_QUARTER = f"{FIRST_YEAR}-Q1"
# From here on NCUA counts a credit union in the state in CharterState, and before in
# the one of its address. Found with the state tables of NCUA's U.S. Map Review: they
# fit the address up to 2022-Q1, and CharterState from 2022-Q2, in all 54 places.
CHARTER_STATE_FROM = "2022-Q2"
# The files have the trade names of credit unions since then.
TRADE_NAMES_FROM = "2013-Q3"
# Loans to other credit unions are part of the loans from this quarter on.
NEW_LOANS_FROM = "2022-Q1"

# CU_TYPE, from Report1.txt in each file.
KINDS = {
    "1": "federal",
    "2": "state-chartered, federally insured",
    "3": "state-chartered, not federally insured",
}


# File -> name here -> account, from AcctDesc.txt in each file.
ACCOUNTS = {
    "fs220.txt": {
        "members": "ACCT_083",
        "assets": "ACCT_010",
        "shares_and_deposits": "ACCT_018",
        "loans": "ACCT_025B",
    },
    "fs220a.txt": {"net_income_year_to_date": "ACCT_661A"},
}
MEASURES = [name for accounts in ACCOUNTS.values() for name in accounts]

NATION = "United States"
Frequency = Literal["quarter", "year"]

# Each quarter is a file of 8 MB. This many hold every year since 2008.
MAX_QUARTERS = 20
DEFAULT_QUARTERS = 5
# Places that still get the default number of quarters, and not the newest one alone.
FEW_PLACES = 3
# About 90 KB, under the limit of an answer.
MAX_ROWS = 300
MAX_FOUND = 50
