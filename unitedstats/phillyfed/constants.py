SITE = "https://www.philadelphiafed.org"
PAGE = f"{SITE}/surveys-and-data/real-time-data-research/employ"
# One column for each month since December 1964: the whole series as it stood then. A
# new one is added at the end of each month.
FOLDER = f"{SITE}/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/data-files/xlsx/"
FILE = f"{FOLDER}employMvMd.xlsx"

SERIES_ID = "CES0000000001"
TITLE = "Total nonfarm payroll employment"
UNITS = "Thousands of persons"

MAX_MONTHS = 24
DEFAULT_MONTHS = 6

# Real GDP: one column for each month since November 1965, with the series as it stood in
# the middle of that month.
GDP_PAGE = f"{SITE}/surveys-and-data/real-time-data-research/routput"
GDP_FILE = f"{FOLDER}routputMvQd.xlsx"
GDP_UNITS = "Percent change from the quarter before, at an annual rate"
# BEA's headline measure was GNP before this vintage.
GDP_SINCE = "1991-12"
MAX_QUARTERS = 20
DEFAULT_QUARTERS = 4

# philadelphiafed.org/about-us/privacy-notice, "Appropriate Use", read 2026-12-25.
LICENCE = (
    "The Federal Reserve Bank of Philadelphia allows its website's content to be used "
    "for informational, educational, and research purposes only "
    f"({SITE}/about-us/privacy-notice). The figures are those of the agency "
    "that published them."
)
NOTICE = (
    "UnitedStats is not affiliated with or endorsed by the Federal Reserve Bank of "
    "Philadelphia, which provides its content as is, with no warranty."
)
