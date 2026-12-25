SITE = "https://www.philadelphiafed.org"
PAGE = f"{SITE}/surveys-and-data/real-time-data-research/employ"
# One column for each month since December 1964: the whole series as it stood then.
FILE = (
    f"{SITE}/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/data-files/xlsx/"
    "employMvMd.xlsx"
)
# The Philadelphia Fed adds a column at the end of each month.
CACHE_SECONDS = 6 * 60 * 60

SERIES_ID = "CES0000000001"
TITLE = "Total nonfarm payroll employment"
UNITS = "Thousands of persons"

MAX_MONTHS = 24
DEFAULT_MONTHS = 6

# philadelphiafed.org/about-us/privacy-notice, "Appropriate Use", read 2026-12-25.
LICENCE = (
    "The Federal Reserve Bank of Philadelphia allows its website's content to be used "
    "for informational, educational, and research purposes only "
    f"({SITE}/about-us/privacy-notice). The figures are BLS's."
)
NOTICE = (
    "UnitedStats is not affiliated with or endorsed by the Federal Reserve Bank of "
    "Philadelphia, which provides its content as is, with no warranty."
)
