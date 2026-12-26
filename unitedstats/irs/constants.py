"""Addresses and codes, read in the IRS files and their guides on 2026-12-24."""

from collections.abc import Sequence
from typing import Literal, NamedTuple

from unitedstats.census.constants import STATE_FIPS

FILES = "https://www.irs.gov/pub/irs-soi"
INCOME_PAGE = "https://www.irs.gov/statistics/soi-tax-stats-historic-table-2"
MIGRATION_PAGE = "https://www.irs.gov/statistics/soi-tax-stats-migration-data"
# Each file comes out once a year.
CACHE_SECONDS = 6 * 60 * 60

# Tax years. 2012 has a file too, but 2013 has none in this format.
INCOME_FIRST_YEAR = 2014
# Year of the second return: 2012 is the move between the 2011 and 2012 filings.
MIGRATION_FIRST_YEAR = 2012
# The newest files when this was written. The server looks for later ones itself.
INCOME_KNOWN_YEAR = 2023
MIGRATION_KNOWN_YEAR = 2024
# From this year on, IRS matches about 5 percent more returns than before.
NEW_MATCHING_YEAR = 2023
# DeWaard et al. (2021), https://doi.org/10.1007/s11113-021-09663-6, studied the
# files up to this one and advise against using them.
LAST_VOLATILE_YEAR = 2018

POSTAL = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR",
    "California": "CA", "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE",
    "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI",
    "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
    "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV",
    "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY",
    "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI",
    "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX",
    "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}  # fmt: skip
# Postal code -> name, for the 50 states and the District of Columbia.
STATES = {code: name for name, code in POSTAL.items()}
FIPS_TO_POSTAL = {STATE_FIPS[name]: code for name, code in POSTAL.items()}
# The income file also has these.
AREAS = {
    "US": "United States",
    "PR": "Puerto Rico",
    "OA": "Other areas (abroad, military addresses and territories)",
}

ItemName = Literal[
    "agi",
    "total_income",
    "wages",
    "interest",
    "dividends",
    "business_income",
    "capital_gains",
    "ira_distributions",
    "pensions",
    "social_security",
    "unemployment",
    "partnership_income",
    "itemized_deductions",
    "state_local_income_tax",
    "real_estate_tax",
    "mortgage_interest",
    "charitable_contributions",
    "taxable_income",
    "income_tax",
    "total_tax",
    "earned_income_credit",
    "additional_child_tax_credit",
    "refunds",
]


class Item(NamedTuple):
    description: str
    returns: str
    amount: str


def _item(code: str, description: str) -> Item:
    return Item(description, f"N{code}", f"A{code}")


# The guide of the 2022 file calls the item "refundable child tax credit or additional
# child tax credit" (irs.gov/pub/irs-soi/22incmdocguide.doc, read 2026-12-25).
CHILD_CREDIT_WARNING = (
    "For 2021 additional_child_tax_credit also counts the refundable child tax credit. "
    "That year the law made the credit larger and all of it refundable, so the amount is "
    "several times that of other years. Do not read the jump as a trend."
)


def item_warnings(items: Sequence[ItemName], years: Sequence[int]) -> list[str]:
    child = "additional_child_tax_credit" in items and 2021 in years
    return [CHILD_CREDIT_WARNING] if child else []


ITEMS: dict[ItemName, Item] = {
    "agi": Item("Adjusted gross income (AGI), less deficit", "N1", "A00100"),
    "total_income": _item("02650", "Total income"),
    "wages": _item("00200", "Salaries and wages"),
    "interest": _item("00300", "Taxable interest"),
    "dividends": _item("00600", "Ordinary dividends"),
    "business_income": _item("00900", "Business or professional net income"),
    "capital_gains": _item("01000", "Net capital gain, less loss"),
    "ira_distributions": _item("01400", "Taxable IRA distributions"),
    "pensions": _item("01700", "Taxable pensions and annuities"),
    "social_security": _item("02500", "Taxable Social Security benefits"),
    "unemployment": _item("02300", "Unemployment compensation"),
    "partnership_income": _item("26270", "Partnership and S-corporation net income"),
    "itemized_deductions": _item("04470", "Itemized deductions"),
    "state_local_income_tax": _item(
        "18425", "State and local income taxes on Schedule A, before the limit"
    ),
    "real_estate_tax": _item(
        "18500", "Real estate taxes on Schedule A, before the limit"
    ),
    "mortgage_interest": _item("19300", "Mortgage interest deducted"),
    "charitable_contributions": _item("19700", "Charitable contributions deducted"),
    "taxable_income": _item("04800", "Taxable income"),
    "income_tax": _item("06500", "Federal income tax after credits"),
    "total_tax": _item(
        "10300", "Total tax liability: income tax plus self-employment and other taxes"
    ),
    "earned_income_credit": _item("59660", "Earned income tax credit"),
    "additional_child_tax_credit": _item(
        "11070", "Additional child tax credit, the part paid out as a refund"
    ),
    "refunds": _item("11902", "Overpayments refunded"),
}

ALL_CLASSES = 0
# Size of AGI, as the file numbers it.
CLASSES = {
    ALL_CLASSES: "All returns",
    1: "Under $1",
    2: "$1 under $10,000",
    3: "$10,000 under $25,000",
    4: "$25,000 under $50,000",
    5: "$50,000 under $75,000",
    6: "$75,000 under $100,000",
    7: "$100,000 under $200,000",
    8: "$200,000 under $500,000",
    9: "$500,000 under $1,000,000",
    10: "$1,000,000 or more",
}

# Our own cap, to keep a reply readable.
MAX_ROWS = 600

LICENCE = (
    "The IRS states no licence or limit on reuse with these files. They are works of "
    "the U.S. government, which have no copyright in the United States (17 U.S.C. 105)."
)


def income_url(year: int) -> str:
    # The file name counts the areas in it, and 2018 has a name of its own.
    if year == 2018:
        return f"{FILES}/18in55cmagi.csv"
    return f"{FILES}/{year % 100:02}in{54 if year < 2018 else 55}cmcsv.csv"


def migration_url(year: int, inflow: bool) -> str:
    flow = "inflow" if inflow else "outflow"
    return f"{FILES}/state{flow}{(year - 1) % 100:02}{year % 100:02}.csv"
