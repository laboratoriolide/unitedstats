"""Addresses and fixed facts, read on census.gov on 2026-12-23. No key is needed."""

from datetime import time

CACHE_SECONDS = 6 * 60 * 60
# Of the trade figures, Eastern time (census.gov/foreign-trade/schedule.html, read
# 2026-12-25). The page does not say when the file by country follows.
TRADE_RELEASE = time(8, 30)
# Of retail sales and housing starts, then of construction spending and homeownership
# (census.gov/economic-indicators/calendar-listview.html, read 2026-12-25).
INDICATOR_RELEASES = (time(8, 30), time(10))

TRADE_FILE = "https://www.census.gov/foreign-trade/balance/country.xlsx"
TRADE_PAGE = "https://www.census.gov/foreign-trade/balance/"

ACS_FILES = "https://www2.census.gov/programs-surveys/acs/summary_file"
# Earlier years are published in another layout.
ACS_FIRST_YEAR = 2021

# Every dataset of the Census data API. This list and those of variables need no key.
API_CATALOGUE = "https://api.census.gov/data.json"

POPULATION_FILES = "https://www2.census.gov/programs-surveys/popest/datasets"

# Poverty and median income of every county (SAIPE).
SMALL_AREA_FILES = "https://www2.census.gov/programs-surveys/saipe/datasets"

# Jobs and payroll of every county (CBP), and the names of its county codes.
COUNTY_BUSINESS_FILES = "https://www2.census.gov/programs-surveys/cbp/datasets"
COUNTY_BUSINESS_NAMES = (
    "https://www2.census.gov/programs-surveys/cbp/technical-documentation/reference/"
    "state-county-geography-reference"
)

# The yearly reports on income, poverty and health insurance. New ones come out each
# September under new numbers: update the year, the numbers and the file names together.
REPORT_YEAR = 2025
REPORT_NUMBER = "P60-289"
REPORT_FILES = "https://www2.census.gov/programs-surveys/demo/tables/p60/289"
REPORT_PAGE = "https://www.census.gov/library/publications/2026/demo/p60-289.html"
REPORT_TABLES = 12

POVERTY_NUMBER = "P60-290"
POVERTY_FILES = "https://www2.census.gov/programs-surveys/demo/tables/p60/290"
POVERTY_PAGE = "https://www.census.gov/library/publications/2026/demo/p60-290.html"
# In the order of their numbers. Table 19, thresholds by metro area, is a calculator made
# of formulas, so it is not read.
POVERTY_TABLES = (
    "table_1_opm_person",
    "table_2_opm_family",
    "table_3_opm_hist",
    "table_4_spm_person",
    "table_5_spm_program_effect_rates",
    "table_6_spm_program_effect_counts",
    "table_7_spm_opm_plus_person",
    "table_8_spm_hist",
    "table_9_opm_plus_hist",
    "table_10_opm_thresh",
    "table_11_spm_thresh",
    "table_12_hstpov2",
    "table_13_hstpov4",
    "table_14_opm_income_pov_ratios",
    "table_15_opm_state_grid",
    "table_16_spm_opm_plus_income_pov_ratios",
    "table_17_spm_opm_state",
    "table_18_spm_opm_state_by_age",
)

INSURANCE_NUMBER = "P60-291"
INSURANCE_FILES = "https://www2.census.gov/programs-surveys/demo/tables/p60/291"
INSURANCE_PAGE = "https://www.census.gov/library/publications/2026/demo/p60-291.html"
INSURANCE_TABLES = 8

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
