"""Addresses, terms and headline series of the Board's G.17, G.19 and H.15 releases.

The Board publishes each release as one zipped XML file, with no key. It is retiring
its Data Download Program on July 1, 2027 and names these files as a replacement
(https://www.federalreserve.gov/feeds/g19.html, read 2026-12-24).
"""

from datetime import time
from typing import Literal, NamedTuple

ReleaseId = Literal["G17", "G19", "H15"]


class Release(NamedTuple):
    title: str
    url: str
    page: str
    # Eastern time, federalreserve.gov/newsevents/2026-december.htm and, for H.15, its
    # own page. Read 2026-12-25.
    time: time


RELEASES: dict[ReleaseId, Release] = {
    "G17": Release(
        "G.17 Industrial Production and Capacity Utilization",
        "https://www.federalreserve.gov/releases/g17/data/FRB_g17_xml.zip",
        "https://www.federalreserve.gov/releases/g17/current/",
        time(9, 15),
    ),
    "G19": Release(
        "G.19 Consumer Credit",
        "https://www.federalreserve.gov/releases/g19/data/FRB_g19_xml.zip",
        "https://www.federalreserve.gov/releases/g19/current/",
        time(15),
    ),
    "H15": Release(
        "H.15 Selected Interest Rates",
        "https://www.federalreserve.gov/releases/h15/data/FRB_h15_xml.zip",
        "https://www.federalreserve.gov/releases/h15/",
        time(16, 15),
    ),
}

AGENCY = "Board of Governors of the Federal Reserve System"
# federalreserve.gov/disclaimer.htm, read 2026-12-24. The site has no robots.txt.
LICENCE = (
    "Public domain. Cite the Board as the source "
    "(https://www.federalreserve.gov/disclaimer.htm)."
)

DEFAULT_YEARS = 3
# The first year of the longest series in the three releases.
FIRST_YEAR = 1919
MAX_SERIES = 25
MAX_OBSERVATIONS = 3_000
MAX_MATCHES = 20

# Each G.17 name starts with what it measures, which its own description leaves out.
G17_MEASURES = {
    "IP": "Industrial production",
    "CAP": "Industrial capacity",
    "CAPUTL": "Capacity utilization",
    "GVIP": "Gross value of products",
    "RIW": "Relative importance in industrial production",
    "MVA": "Motor vehicles",
    "DIFF": "Industrial production",
}

# How H.15 names start: federal funds, commercial paper, prime rate, discount rate,
# Treasury bills and Treasury yields. G.19 has other names that start with RI.
H15_NAMES = ("RIFSPFF", "RIFSPP", "RIFSPBLP", "RIFSRP", "RIFSGF", "RIFLGF")

# KW is electric power use, which ended in 2005. "discontinued" holds the H.15 rates
# that ended by 2016. Some belong to others (Moody's, Freddie Mac, Bond Buyer), so the
# Board's public domain notice does not cover them.
SKIPPED_DATASETS = frozenset({"KW", "discontinued"})
# Two-week averages, which only the federal funds rate has.
SKIPPED_FREQUENCIES = frozenset({"67"})

# Headline series -> everyday words their descriptions leave out.
HEADLINES = {
    "IP.B50001.S": "industrial output factory g17",
    "IP.B00004.S": "factory output g17",
    "IP.G21.S": "oil gas coal output g17",
    "IP.G2211A2.S": "utility power output g17",
    "CAPUTL.B50001.S": "capacity use slack g17",
    "CAPUTL.B00004.S": "factory capacity use slack g17",
    "MVA.TOTASS.S": "car truck auto production built g17",
    "DTCTL.M": "household debt outstanding g19",
    "DTCTLR.M": "credit card debt outstanding g19",
    "DTCTLN.M": "auto student loan debt outstanding g19",
    "DTCTL_@%A_BA.M": "household debt growth g19",
    "DTCTLR_@%A_BA.M": "credit card debt growth g19",
    "DTCTLN_@%A_BA.M": "auto student loan debt growth g19",
    "DTCTLNS_N.M": "student debt g19",
    "DTCTLNV_N.M": "car auto loan debt g19",
    "RIFSPBCICCI_N.M": "credit card apr g19",
    "RIFSPBCICC_N.M": "credit card apr g19",
    "RIFLPBCIANM60_N.M": "car auto loan rate g19",
    "RIFLPBCIPLM24_N.M": "personal loan rate g19",
    "RIFLGFCY10_N.B": "treasury bond note interest rate h15",
    "RIFLGFCY02_N.B": "treasury bond note interest rate h15",
    "RIFLGFCY30_N.B": "treasury bond interest rate h15",
    "RIFLGFCM03_N.B": "treasury bill interest rate h15",
    "RIFLGFCY10_XII_N.B": "treasury bond real tips interest rate h15",
    "RIFLGFCY10_N.M": "treasury bond note interest rate h15",
    "RIFSPBLP_N.D": "bank interest h15",
    "RIFSRP_F02_N.D": "discount window interest fed h15",
    "RIFSPFF_N.M": "fed funds interest rate h15",
}
