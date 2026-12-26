"""Addresses, terms and names of EPA's yearly air quality files.

Read on aqs.epa.gov and rconnect-public.epa.gov/AirData on 2026-12-25. The files need no
key, unlike the AQS API, and aqs.epa.gov has no robots.txt.
"""

from typing import Literal

from unitedstats.ers.constants import STATES as FIFTY_AND_DC

Level = Literal["county", "metro"]

FOLDER = "https://aqs.epa.gov/aqsweb/airdata"
PAGE = f"{FOLDER}/download_files.html"
FILE_LIST = f"{FOLDER}/file_list.csv"
# The part of a file's name that says what its rows are.
IN_FILE: dict[Level, str] = {"county": "county", "metro": "cbsa"}
# Its "Frequent Questions" give the citation and say that the data are public domain.
CITED_PAGE = "https://www.epa.gov/outdoor-air-quality-data"
LICENCE = (
    "Public domain. EPA gives no warranty of accuracy or utility "
    "(https://edg.epa.gov/EPA_Data_License.html)."
)
# EPA replaces the files twice a year.
CACHE_SECONDS = 24 * 60 * 60

FIRST_YEAR = 1980
# The national network of PM2.5 monitors was set up from 1999 to 2001.
PM25_YEAR = 2001

# Our names of the days by category -> the columns.
CATEGORIES = {
    "good_days": "Good Days",
    "moderate_days": "Moderate Days",
    "unhealthy_for_sensitive_days": "Unhealthy for Sensitive Groups Days",
    "unhealthy_days": "Unhealthy Days",
    "very_unhealthy_days": "Very Unhealthy Days",
    "hazardous_days": "Hazardous Days",
}
STATISTICS = {
    "days_with_aqi": "Days with AQI",
    "median_aqi": "Median AQI",
    "percentile_90_aqi": "90th Percentile AQI",
    "max_aqi": "Max AQI",
}
POLLUTANTS = {
    "CO": "Days CO",
    "NO2": "Days NO2",
    "Ozone": "Days Ozone",
    "PM2.5": "Days PM2.5",
    "PM10": "Days PM10",
}

STATES = FIFTY_AND_DC | {"Puerto Rico": "PR", "Virgin Islands": "VI"}
NATION_NAMES = frozenset({"us", "u s", "usa", "united states", "america"})

DEFAULT_YEARS = 10
# Places that still get the default number of years, and not the newest one alone.
FEW_PLACES = 3
# About 75 KB, under the limit of an answer.
MAX_ROWS = 150
MAX_RANKED = 100
