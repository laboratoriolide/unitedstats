"""Pages, terms and names of the SNAP files, read on fna.usda.gov on 2026-12-24.

No key is needed, and robots.txt allows the page and files. The agency was the Food and
Nutrition Service (FNS) before; fns.usda.gov sends its visitors to this site.
"""

from unitedstats.ers.constants import LICENCE, NATION
from unitedstats.ers.constants import STATES as FIFTY_AND_DC

__all__ = ["LICENCE", "NATION"]

SITE = "https://www.fna.usda.gov"
PAGE = f"{SITE}/pd/supplemental-nutrition-assistance-program-snap"
AGENCY = "U.S. Department of Agriculture, Food and Nutrition Administration"
CACHE_SECONDS = 6 * 60 * 60

# File names on the page. The number at the end changes with each release.
MONTHLY_FILE = r"snap-zip-fy69tocurrent-\d+\.zip"
COSTS_FILE = r"snap-annualsummary-\d+\.xlsx"
# One workbook per fiscal year in the zip: FY89.xls to FY19.xls, then FY20.xlsx on.
YEAR_FILE = r"FY(\d\d)\.xlsx?"

# The zip has monthly national figures before this, in another layout, and no states.
FIRST_YEAR = 1989
FIRST_COSTS_YEAR = 1969

STATES = FIFTY_AND_DC | {"Guam": "GU", "Virgin Islands": "VI"}
ALL_STATES = "all states"
# They get a grant of their own in place of SNAP, so the files have no figures.
OTHER_PROGRAM = {
    "puerto rico": "Puerto Rico",
    "pr": "Puerto Rico",
    "american samoa": "American Samoa",
    "as": "American Samoa",
    "northern mariana islands": "the Northern Mariana Islands",
    "mp": "the Northern Mariana Islands",
}

DEFAULT_YEARS = 5
# A year and the same month of the year before.
DEFAULT_MONTHS = 13
DEFAULT_COST_YEARS = 10
# Places that still get the default number of periods, and not the newest one alone.
FEW_PLACES = 3
# About 90 KB, under the limit of an answer.
MAX_ROWS = 450
