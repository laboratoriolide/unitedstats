"""Addresses and fixed facts, read on ncei.noaa.gov on 2026-12-24. No key is needed."""

from typing import Literal, NamedTuple

FILES = "https://www.ncei.noaa.gov/pub/data/cirs/climdiv"
# Holds the date in the names of the current files, such as 20261207.
DATE_FILE = f"{FILES}/procdate.txt"
PAGE = "https://www.ncei.noaa.gov/access/monitoring/climate-at-a-glance/"
# County names. The 2020 list has the eight counties of Connecticut, as NOAA does.
COUNTY_NAMES = (
    "https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt"
)
# NOAA replaces the files once a month, near the eighth.
CACHE_SECONDS = 6 * 60 * 60

MeasureName = Literal[
    "average_temperature",
    "maximum_temperature",
    "minimum_temperature",
    "precipitation",
]
Span = Literal["month", "winter", "spring", "summer", "fall", "year", "year_to_date"]
Level = Literal["state", "county"]


class Measure(NamedTuple):
    file: str
    element: str
    units: str
    description: str


MEASURES: dict[MeasureName, Measure] = {
    "average_temperature": Measure(
        "tmpc", "02", "degrees Fahrenheit", "Average temperature, day and night"
    ),
    "maximum_temperature": Measure(
        "tmax", "27", "degrees Fahrenheit", "Average of the daily highs"
    ),
    "minimum_temperature": Measure(
        "tmin", "28", "degrees Fahrenheit", "Average of the daily lows"
    ),
    "precipitation": Measure(
        "pcpn", "01", "inches", "Total rain and melted snow over the period"
    ),
}

# (years back, month) of each month in the span. Winter takes the year it ends in.
SEASONS: dict[str, tuple[tuple[int, int], ...]] = {
    "winter": ((1, 12), (0, 1), (0, 2)),
    "spring": ((0, 3), (0, 4), (0, 5)),
    "summer": ((0, 6), (0, 7), (0, 8)),
    "fall": ((0, 9), (0, 10), (0, 11)),
    "year": tuple((0, month) for month in range(1, 13)),
}

# In the order of NOAA's own state codes, 1 to 50. They are not FIPS codes.
STATES = {
    "AL": "Alabama", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida",
    "GA": "Georgia", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
    "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
    "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "HI": "Hawaii",
    "AK": "Alaska",
}  # fmt: skip
NATION = "110"
HAWAII, ALASKA = "049", "050"
REGIONS = {
    "101": "Northeast region",
    "102": "East North Central region",
    "103": "Central region",
    "104": "Southeast region",
    "105": "West North Central region",
    "106": "South region",
    "107": "Southwest region",
    "108": "Northwest region",
    "109": "West region",
}
# NOAA files the District of Columbia as a county of Maryland.
DC_FIPS, DC_CODE = "11001", "18511"

# The years NOAA compares with. The files start later for Alaska and Hawaii.
BASE = (1901, 2000)
ALASKA_BASE = (1925, 2000)
HAWAII_BASE = (1991, 2020)

MAX_PLACES = 60
# Our own caps, to keep a reply readable.
MAX_OBSERVATIONS = 2_000
MAX_RANKED = 100

LICENCE = (
    "Public domain: published under CC0 1.0 "
    "(https://catalog.data.gov/dataset/noaa-monthly-u-s-climate-divisional-database-"
    "nclimdiv). NOAA asks to be cited."
)
NOTICE = (
    "NOAA and NCEI cannot provide any warranty as to the accuracy, reliability, or "
    "completeness of furnished data."
)
