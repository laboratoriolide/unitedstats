from typing import Literal, NamedTuple

# Yearbook of Immigration Statistics. DHS renumbers its tables between editions, so
# the edition and the table numbers change together, by hand.
EDITION = 2024
YEARBOOK = f"https://ohss.dhs.gov/topics/immigration/yearbook/{EDITION}"
YEARBOOK_CACHE_SECONDS = 24 * 60 * 60

Measure = Literal["permanent_residents", "naturalizations"]


class Table(NamedTuple):
    number: int
    title: str

    @property
    def url(self) -> str:
        return f"{YEARBOOK}/table{self.number}"


TABLES: dict[Measure, Table] = {
    "permanent_residents": Table(
        3, "Persons Obtaining Lawful Permanent Resident Status by Country of Birth"
    ),
    "naturalizations": Table(22, "Persons Naturalized by Country of Birth"),
}
CLASS_TABLE = Table(
    10,
    "Persons Obtaining Lawful Permanent Resident Status by Broad Class of Admission "
    "and Country of Birth",
)

# CBP lists its encounter files here and adds a new one each month.
CBP = "https://www.cbp.gov/"
ENCOUNTERS_PAGE = f"{CBP}document/stats/nationwide-encounters"
# cbp.gov/robots.txt, read 2026-12-24, closes this folder to programs. It holds the
# file for fiscal 2020 to 2023, so the encounters start in fiscal 2021.
CLOSED_FOLDER = "/sites/default/files/assets/documents/"
ENCOUNTERS_CACHE_SECONDS = 6 * 60 * 60

Border = Literal["all", "southwest", "northern", "other"]
BORDERS: dict[Border, str] = {
    "all": "Nationwide",
    "southwest": "Southwest Land Border",
    "northern": "Northern Land Border",
    "other": "Other",
}
# In the order of the fiscal year, which starts in October.
MONTHS = ("OCT", "NOV", "DEC", "JAN", "FEB", "MAR") + (
    "APR", "MAY", "JUN", "JUL", "AUG", "SEP",
)  # fmt: skip

TOTAL = "Total"
MAX_COUNTRIES = 25
TOP = 10

LICENCE = (
    "DHS and CBP describe their websites as public domain "
    "(https://www.dhs.gov/linking-policy, "
    "https://www.cbp.gov/site-policy-notices/linking-policy). Their seals and names "
    "may not be used to suggest endorsement."
)
NOTICE = "UnitedStats is not affiliated with or endorsed by DHS or CBP."

DEMONYMS = {
    "mexican": "Mexico", "cuban": "Cuba", "costa rican": "Costa Rica",
    "guatemalan": "Guatemala", "honduran": "Honduras", "nicaraguan": "Nicaragua",
    "panamanian": "Panama", "salvadoran": "El Salvador", "argentinean": "Argentina",
    "bolivian": "Bolivia", "chilean": "Chile", "colombian": "Colombia",
    "ecuadorian": "Ecuador", "paraguayan": "Paraguay", "peruvian": "Peru",
    "uruguayan": "Uruguay", "venezuelan": "Venezuela", "brazilian": "Brazil",
    "haitian": "Haiti", "indian": "India", "chinese": "China",
    "filipino": "Philippines", "afghan": "Afghanistan", "syrian": "Syria",
    "somali": "Somalia", "ukrainian": "Ukraine", "russian": "Russia",
}  # fmt: skip
