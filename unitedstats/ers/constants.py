"""Pages, terms and names of the ERS files, read on ers.usda.gov on 2026-12-24.

No key is needed. The ERS "Data API" asks for one, so it is not used. robots.txt
allows the pages and files.
"""

from typing import Literal

SITE = "https://www.ers.usda.gov"
AGENCY = "U.S. Department of Agriculture, Economic Research Service"
# usda.gov/policies-and-links
LICENCE = (
    "Public domain. USDA asks to be credited as the source "
    "(https://www.usda.gov/policies-and-links)."
)
CACHE_SECONDS = 6 * 60 * 60

FOOD_PAGE = f"{SITE}/data-products/food-price-outlook"
FARM_PAGE = (
    f"{SITE}/data-products/farm-income-and-wealth-statistics/"
    "data-files-us-and-state-level-farm-income-and-wealth-statistics"
)
SECURITY_PAGE = (
    f"{SITE}/topics/food-nutrition-assistance/food-security-in-the-us/"
    "interactive-charts-and-highlights"
)

Stage = Literal["consumer", "producer"]
# File names on the pages. The years in them, and the ?v= after them, change.
OUTLOOK_FILES: dict[Stage, str] = {
    stage: rf"changes-in-{stage}-price-indexes-\d{{4}}-through-\d{{4}}\.csv"
    for stage in ("consumer", "producer")
}
ANNUAL_FILES: dict[Stage, str] = {
    stage: rf"annual-percent-changes-in-selected-{stage}-price-indexes"
    r"-\d{4}-through-\d{4}\.csv"
    for stage in ("consumer", "producer")
}
FORECAST_FILES: dict[Stage, str] = {
    "consumer": r"historical-consumer-price-index-cpi-forecast-series\.csv",
    "producer": r"historical-producer-price-index-ppi-forecast-series\.csv",
}
FARM_FILES = r"[a-z]+-\d{1,2}-\d{4}-release\.zip"
SECURITY_FILE = r"data-file-for-interactive-charts\.xlsx"

FIRST_FOOD_YEAR = 1974
# Forecasts dated earlier are what today's method would have given, not what ERS said.
FORECASTS_AS_PUBLISHED_SINCE = 2023

MAX_SERIES = 25
MAX_MATCHES = 20
MAX_OBSERVATIONS = 3_000
DEFAULT_YEARS = 5

FARM_UNITS = {
    "$1,000": "Thousands of dollars",
    "$1,000 per farm": "Thousands of dollars per farm",
    "Percent": "Percent",
    "Ratio": "Ratio",
}
# The file calls it a percent, but gives 0.18 for 18 percent.
RATIO_SERIES = frozenset({"RTAPROP--P"})

# Headline farm series -> everyday words their titles leave out.
FARM_HEADLINES = {
    "FIANTFI--P": "farm profit earnings",
    "FIANTCI--P": "farm cash profit earnings net cash farm income",
    "CRAAC--VAP": "farm sales revenue agricultural",
    "CRACO--VAP": "crop sales revenue",
    "CRALV--VAP": "animal sales revenue",
    "GPAGPTLVAP": "farm subsidy subsidies direct aid farmers",
    "EXAPE--INP": "farm costs spending",
    "FAAFA--EXP": "farm wealth",
    "FDAFD--EXP": "farmers owe borrowing",
    "FEAFE--EXP": "farm net worth wealth",
    "RTASODAEXP": "farm leverage",
}

STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR",
    "California": "CA", "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE",
    "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA", "Hawaii": "HI",
    "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
    "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV",
    "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY",
    "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT",
    "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
    "Wisconsin": "WI", "Wyoming": "WY",
}  # fmt: skip
NATION = "United States"
ALL_STATES = "all states"
