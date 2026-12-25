from typing import Literal, NamedTuple

Frequency = Literal["fiscal_year", "quarter", "month"]
Location = Literal["place_of_performance", "recipient"]
RankBy = Literal["agency", "state", "country"]
AwardType = Literal[
    "contracts",
    "contract_vehicles",
    "grants",
    "direct_payments",
    "loans",
    "other",
]


class Kind(NamedTuple):
    # The field of a reply of spending_over_time.
    field: str
    # The codes of references/award_types. Those with an F are newer names.
    codes: tuple[str, ...]


KINDS: dict[AwardType, Kind] = {
    "contracts": Kind("Contract_Obligations", ("A", "B", "C", "D")),
    "contract_vehicles": Kind(
        "Idv_Obligations",
        (
            "IDV_A",
            "IDV_B",
            "IDV_B_A",
            "IDV_B_B",
            "IDV_B_C",
            "IDV_C",
            "IDV_D",
            "IDV_E",
        ),
    ),
    "grants": Kind("Grant_Obligations", ("02", "03", "04", "05", "F001", "F002")),
    "direct_payments": Kind("Direct_Obligations", ("06", "10", "F006", "F007")),
    "loans": Kind("Loan_Obligations", ("07", "08", "F003", "F004")),
    "other": Kind(
        "Other_Obligations", ("09", "11", "-1", "F005", "F008", "F009", "F010")
    ),
}

API = "https://api.usaspending.gov/api/v2/search/"
PAGE = "https://www.usaspending.gov/search"
# The search endpoints refuse dates before 2007-10-01.
FIRST_YEAR = 2008
# A query over every year took 30 seconds on 2026-12-24.
# Under the 120 seconds of a tool, so that the error can say what failed.
TIMEOUT = 100.0
# The site loads new records every night.
CACHE_SECONDS = 6 * 60 * 60
# The most rows spending_by_category sends in one page.
PAGE_SIZE = 100
# api.usaspending.gov/docs/endpoints says no authorization is needed. Neither site has a
# robots.txt, and data.gov lists the data as public. The tools return totals only: the
# names and addresses of recipients have been subject to Dun & Bradstreet's terms.
LICENCE = (
    "Public data of the U.S. government. USAspending.gov states no licence for it."
)
# usaspending.gov/data/about-the-data-download.pdf, read 2026-12-24.
DEFENSE_LAG_DAYS = 90
DEFENSE = ("DOD", "USACE")
# Assistance listing 97.022, Flood Insurance, is $1.262 trillion of fiscal 2012, and
# DHS $436 billion of 2009, against nothing of that size in 2014.
FLOOD_YEARS = range(2009, 2014)
