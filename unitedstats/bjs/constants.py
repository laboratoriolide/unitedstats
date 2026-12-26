"""Reports, terms and names of the BJS tables, read on bjs.ojp.gov on 2026-12-25.

No key is needed, and the site's robots.txt allows the pages and files. BJS also has an
API with the answers to the survey, at api.ojp.gov. This server does not use it: that
site's robots.txt closes it to programs that fetch for the users of AI assistants. The
tables have the rates and standard errors as published, which is better anyway.
"""

from typing import Literal, NamedTuple, get_args

SITE = "https://bjs.ojp.gov"
AGENCY = "Bureau of Justice Statistics"
# justice.gov/legalpolicies, which the BJS site gives as its legal policies.
LICENCE = (
    "Public domain, unless otherwise indicated. The Department of Justice asks to be "
    "cited as the source (https://www.justice.gov/legalpolicies)."
)
CACHE_SECONDS = 6 * 60 * 60

Survey = Literal["redesigned", "earlier"]
Violent = Literal[
    "Total violent crime",
    "Rape/sexual assault",
    "Robbery",
    "Assault",
    "Aggravated assault",
    "Simple assault",
    "Violent crime excluding simple assault",
    "Domestic violence",
    "Intimate partner violence",
    "Stranger violence",
    "Violent crime with an injury",
    "Violent crime with a weapon",
]
Property = Literal[
    "Total property crime",
    "Burglary/trespassing",
    "Burglary",
    "Trespassing",
    "Motor vehicle theft",
    "Other theft",
    "Vandalism",
]
Crime = Violent | Property
VIOLENT: tuple[str, ...] = get_args(Violent)
PROPERTY: tuple[str, ...] = get_args(Property)
CRIMES = VIOLENT + PROPERTY
# Kinds that only one of the two questionnaires' reports has.
EARLIER_ONLY = (
    "Domestic violence",
    "Intimate partner violence",
    "Stranger violence",
    "Violent crime with an injury",
    "Violent crime with a weapon",
)
NEW_ONLY = ("Vandalism",)

Measure = Literal["rate", "number", "percent_reported"]
Characteristic = Literal[
    "sex",
    "race_or_hispanic_origin",
    "age",
    "marital_status",
    "household_income",
    "residence",
]
# The headings in the table of demographic characteristics.
HEADINGS: dict[Characteristic, str] = {
    "sex": "Sex",
    "race_or_hispanic_origin": "Race/Hispanic origin",
    "age": "Age",
    "marital_status": "Marital status",
    "household_income": "Household income",
}


class Edition(NamedTuple):
    title: str
    number: str
    page: str
    file: str
    # Start of the names in the zip: 'cv24' for cv24t01.csv.
    prefix: str
    survey: Survey
    # Years in the tables by type of crime.
    first: int


def _yearly(year: int, number: str, folder: str = "document") -> Edition:
    prefix = f"cv{year % 100}"
    return Edition(
        f"Criminal Victimization, {year}",
        number,
        f"{SITE}/library/publications/criminal-victimization-{year}",
        f"{SITE}/{folder}/{prefix}.zip",
        prefix,
        "earlier",
        year - 4,
    )


# By the newest year in each, which its tests compare the other years with. A new report
# can have another layout, so it is added by hand: the live check fails when it is out.
EDITIONS: dict[int, Edition] = {
    2025: Edition(
        "Preliminary Victimization Estimates from the NCVS, 2025",
        "NCJ 312234",
        f"{SITE}/library/publications/preliminary-victimization-estimates-ncvs-2025",
        f"{SITE}/document/pvencvs25.zip",
        "pvencvs25",
        "redesigned",
        2024,
    ),
    2024: _yearly(2024, "NCJ 310547"),
    2023: _yearly(2023, "NCJ 309335"),
    2022: _yearly(2022, "NCJ 307089"),
    2021: _yearly(2021, "NCJ 305101", "content/pub/sheets"),
}
NEXT_FILE = f"{SITE}/document/cv25.zip"
NEWEST = max(EDITIONS)
# The last one of the earlier survey, and the only one so far with groups of victims.
LAST_EARLIER = max(y for y, e in EDITIONS.items() if e.survey == "earlier")
FIRST_EDITION = min(EDITIONS)
FIRST_TREND_YEAR = 1993
