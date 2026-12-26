"""Address, terms, codes and years of the NAEP Data Service, read on 2026-12-25.

No key is needed. nationsreportcard.gov has no robots.txt. Its documentation says:
"Data service results are not intended to be stored in spreadsheets or databases because
these results may change over time". So they are cached for a few hours only.
"""

from typing import Literal, NamedTuple

from unitedstats.ers.constants import STATES as FIFTY_AND_DC

SERVICE = "https://www.nationsreportcard.gov/Dataservice/GetAdhocData.aspx"
PAGE = "https://www.nationsreportcard.gov/api_documentation.aspx"
# nationsreportcard.gov/faq.aspx, question 21. It also gives the wording of the citation.
LICENCE = (
    "Public domain. NCES asks to be cited, with the year and name of the assessment "
    "(https://www.nationsreportcard.gov/faq.aspx)."
)
AGENCY = (
    "U.S. Department of Education, Institute of Education Sciences, National Center "
    "for Education Statistics, National Assessment of Educational Progress (NAEP)"
)
CACHE_SECONDS = 6 * 60 * 60

Subject = Literal["reading", "mathematics"]
Grade = Literal[4, 8, 12]
Measure = Literal[
    "average_score",
    "below_basic",
    "at_or_above_basic",
    "at_or_above_proficient",
    "advanced",
]
STATISTICS: dict[Measure, str] = {
    "average_score": "MN:MN",
    "below_basic": "ALC:BB",
    "at_or_above_basic": "ALC:AB",
    "at_or_above_proficient": "ALC:AP",
    "advanced": "ALC:AD",
}

# R2 is the sample without accommodations for students who need them, and R3 the one
# with them. Some years have both.
_SINCE_2003 = tuple(
    f"{year}R3"
    for year in (2003, 2005, 2007, 2009, 2011, 2013, 2015, 2017, 2019, 2022, 2024)
)
_GRADE_12 = tuple(f"{year}R3" for year in (2005, 2009, 2013, 2015, 2019, 2024))
_MATHEMATICS = ("1990R2", "1992R2", "1996R2", "1996R3", "2000R2", "2000R3")
_READING = ("1992R2", "1994R2", "1998R2", "1998R3")


class Scale(NamedTuple):
    code: str
    top: int
    # The assessments known when this was written. The service names the newest one.
    samples: tuple[str, ...]


SCALES: dict[tuple[Subject, Grade], Scale] = {
    ("mathematics", 4): Scale("MRPCM", 500, _MATHEMATICS + _SINCE_2003),
    ("mathematics", 8): Scale("MRPCM", 500, _MATHEMATICS + _SINCE_2003),
    # A new test and a new scale since 2005.
    ("mathematics", 12): Scale("MWPCM", 300, _GRADE_12),
    ("reading", 4): Scale(
        "RRPCM", 500, (*_READING, "2000R2", "2000R3", "2002R3", *_SINCE_2003)
    ),
    ("reading", 8): Scale("RRPCM", 500, (*_READING, "2002R3", *_SINCE_2003)),
    ("reading", 12): Scale("RRPCM", 500, (*_READING, "2002R3", *_GRADE_12)),
}

NATION = "United States"
PUBLIC = "National public"
DODEA = "DoDEA schools"
# As NCES compares them: the states, DC and the schools on military bases.
STATES = FIFTY_AND_DC | {DODEA: "DS"}
PLACES = {NATION: "NT", PUBLIC: "NP"} | STATES | {"Puerto Rico": "PR"}
NAMES = {code: name for name, code in PLACES.items()}
OTHER_NAMES = {
    "us": NATION,
    "usa": NATION,
    "nation": NATION,
    "national": NATION,
    "public": PUBLIC,
    "dodea": DODEA,
}
MAX_PLACES = 5

# Flags of the service. Their numbers add up.
HIGH_VARIATION, NO_DATA, ZERO, LOW_RESPONSE = 4, 64, 128, 2048
SIGNIFICANT = 0.05
