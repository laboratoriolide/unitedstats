from datetime import time
from typing import Literal, NamedTuple

# One file with every index and place. FHFA replaces it at each monthly release.
FILE = "https://www.fhfa.gov/hpi/download/monthly/hpi_master.csv"
PAGE = "https://www.fhfa.gov/data/hpi/datasets"
# FHFA publishes once a month, at 9:00 a.m. Eastern (fhfa.gov/faqs/hpi, read 2026-12-25).
RELEASE_TIME = time(9)

IndexName = Literal["purchase-only", "all-transactions", "expanded-data"]
Frequency = Literal["monthly", "quarterly"]
Level = Literal["division", "state", "metro"]

STEPS_PER_YEAR: dict[Frequency, int] = {"monthly": 12, "quarterly": 4}


class Index(NamedTuple):
    description: str
    # All-transactions indexes are published without seasonal adjustment only.
    adjusted: bool


INDEXES: dict[IndexName, Index] = {
    "purchase-only": Index(
        "Repeat sales of the same homes, with mortgages bought or guaranteed by "
        "Fannie Mae and Freddie Mac. FHFA's headline index",
        True,
    ),
    "all-transactions": Index(
        "Repeat sales plus appraisals from refinancing, for mortgages bought or "
        "guaranteed by Fannie Mae and Freddie Mac",
        False,
    ),
    "expanded-data": Index(
        "Repeat sales, adding FHA loans and county sales records",
        True,
    ),
}

# How the file names each level.
NATIONAL = "USA or Census Division"
LEVELS: dict[Level, str] = {"division": NATIONAL, "state": "State", "metro": "MSA"}

MAX_PLACES = 60
# Our own cap, to keep a reply readable.
MAX_OBSERVATIONS = 2_000
MAX_RANKED = 100
MAX_MATCHES = 25

# fhfa.gov/about/fhfa-policies/website-privacy-policy, sections 10 and 11, read
# 2026-12-24. The wording of NOTICE is FHFA's, and a service has to display it.
NOTICE = "This product uses FHFA data but is neither endorsed nor certified by FHFA."
LICENCE = (
    "FHFA's data are in the public domain and free to reuse "
    "(https://www.fhfa.gov/about/fhfa-policies/website-privacy-policy). It asks for "
    "the attribution 'Source: FHFA HPI®' and for the notice to be displayed."
)
