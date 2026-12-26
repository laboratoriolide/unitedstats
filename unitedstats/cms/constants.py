"""Addresses, terms and names of the CMS data, read on 2026-12-25.

No key is needed. robots.txt of data.cms.gov allows the API's /data address and asks
crawlers to wait 15 seconds between requests, so each answer takes as few as it can.
"""

from unitedstats.ers.constants import NATION
from unitedstats.ers.constants import STATES as FIFTY_AND_DC

__all__ = ["FIFTY_AND_DC", "NATION"]

AGENCY = "Centers for Medicare & Medicaid Services"
# From the API's frequently asked questions, linked from data.cms.gov/api-docs, and the
# licence that both catalogues give.
LICENCE = (
    "Public domain, as a work of the US Government. CMS appreciates being credited, and "
    "its name must not be used to suggest that it endorses anything "
    "(https://www.usa.gov/government-works)."
)
CACHE_SECONDS = 6 * 60 * 60

# CMS's "latest" address of Medicare Monthly Enrollment. It "always points to the most
# recent data release"; each release also has an address of its own.
MEDICARE_API = (
    "https://data.cms.gov/data-api/v1/dataset/d7fabe1e-d19b-4333-9eff-e80e0643f2fd/data"
)
MEDICARE_PAGE = (
    "https://data.cms.gov/summary-statistics-on-beneficiary-enrollment/"
    "medicare-and-medicaid-reports/medicare-monthly-enrollment"
)
# The most rows that the API sends at once.
PAGE_SIZE = 5_000

# The identifier of the dataset stays, and its record names the file of the newest
# release, such as pi-dataset-november-2026-release.csv.
_MEDICAID_ID = "6165f45b-ca93-5bb5-9d06-db29c692a360"
MEDICAID_RECORD = (
    f"https://data.medicaid.gov/api/1/metastore/schemas/dataset/items/{_MEDICAID_ID}"
)
MEDICAID_PAGE = f"https://data.medicaid.gov/dataset/{_MEDICAID_ID}"
MEDICAID_FILES = "https://download.medicaid.gov/"

TERRITORIES = {
    "American Samoa": "AS",
    "Guam": "GU",
    "Northern Mariana Islands": "MP",
    "Puerto Rico": "PR",
    "Virgin Islands": "VI",
}
ALL_STATES = "all states"

DEFAULT_YEARS = 5
# A month and the same month of the year before.
DEFAULT_MONTHS = 13
# Places that still get the default number of periods, and not the newest one alone.
FEW_PLACES = 3
# About 80 KB, under the limit of an answer.
MAX_ROWS = 300
