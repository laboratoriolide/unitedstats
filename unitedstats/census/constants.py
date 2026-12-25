"""Addresses and fixed facts, read on census.gov on 2026-12-23. No key is needed."""

CACHE_SECONDS = 6 * 60 * 60

TRADE_FILE = "https://www.census.gov/foreign-trade/balance/country.xlsx"
TRADE_PAGE = "https://www.census.gov/foreign-trade/balance/"

ACS_FILES = "https://www2.census.gov/programs-surveys/acs/summary_file"
# Earlier years are published in another layout.
ACS_FIRST_YEAR = 2021

# Every dataset of the Census data API. This list and those of variables need no key.
API_CATALOGUE = "https://api.census.gov/data.json"

POPULATION_FILES = "https://www2.census.gov/programs-surveys/popest/datasets"

# The yearly report "Income in the United States". A new one comes out each September
# under a new number: update these three together.
REPORT_YEAR = 2025
REPORT_NUMBER = "P60-289"
REPORT_FILES = "https://www2.census.gov/programs-surveys/demo/tables/p60/289"
REPORT_PAGE = "https://www.census.gov/library/publications/2026/demo/p60-289.html"
REPORT_TABLES = 12

LICENCE = "Census asks to be cited as the source of the original data."
NOTICE = (
    "The Census Bureau is the source of the original data only. Calculations made "
    "from them are not the Census Bureau's."
)

# Two-digit codes that start every state and county identifier.
STATE_FIPS = {
    "Alabama": "01", "Alaska": "02", "Arizona": "04", "Arkansas": "05",
    "California": "06", "Colorado": "08", "Connecticut": "09", "Delaware": "10",
    "District of Columbia": "11", "Florida": "12", "Georgia": "13", "Hawaii": "15",
    "Idaho": "16", "Illinois": "17", "Indiana": "18", "Iowa": "19", "Kansas": "20",
    "Kentucky": "21", "Louisiana": "22", "Maine": "23", "Maryland": "24",
    "Massachusetts": "25", "Michigan": "26", "Minnesota": "27", "Mississippi": "28",
    "Missouri": "29", "Montana": "30", "Nebraska": "31", "Nevada": "32",
    "New Hampshire": "33", "New Jersey": "34", "New Mexico": "35", "New York": "36",
    "North Carolina": "37", "North Dakota": "38", "Ohio": "39", "Oklahoma": "40",
    "Oregon": "41", "Pennsylvania": "42", "Rhode Island": "44", "South Carolina": "45",
    "South Dakota": "46", "Tennessee": "47", "Texas": "48", "Utah": "49",
    "Vermont": "50", "Virginia": "51", "Washington": "53", "West Virginia": "54",
    "Wisconsin": "55", "Wyoming": "56", "Puerto Rico": "72",
}  # fmt: skip
