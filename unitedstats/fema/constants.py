from typing import Literal, NamedTuple


class Dataset(NamedTuple):
    # The name of the endpoint, and of the list inside its reply.
    entity: str
    # As FEMA's own citations write it, with the version.
    title: str
    # The dataset's page, for people.
    page: str
    fields: tuple[str, ...]

    @property
    def url(self) -> str:
        return f"{BASE}{self.entity}"


BASE = "https://www.fema.gov/api/open/v1/"
_PAGES = "https://www.fema.gov/openfema-data-page/"
# The most rows OpenFEMA sends at once. Each dataset has about 5,000.
PAGE_SIZE = 10_000
CACHE_SECONDS = 6 * 60 * 60

DECLARATIONS = Dataset(
    "FemaWebDisasterDeclarations",
    "FEMA Web Disaster Declarations - v1",
    _PAGES + "fema-web-disaster-declarations-v1",
    (
        "disasterNumber",
        "declarationDate",
        "disasterName",
        "declarationType",
        "stateCode",
        "stateName",
        "incidentType",
    ),
)
SUMMARIES = Dataset(
    "FemaWebDisasterSummaries",
    "FEMA Web Disaster Summaries - v1",
    _PAGES + "fema-web-disaster-summaries-v1",
    (
        "disasterNumber",
        "totalNumberIaApproved",
        "totalAmountIhpApproved",
        "totalObligatedAmountPa",
        "totalObligatedAmountHmgp",
    ),
)

GroupBy = Literal["year", "state", "incident_type"]
DeclarationType = Literal["major_disaster", "emergency", "fire"]
# The names FEMA uses in declarationType. "Fire Suppression" ended in 2002.
DECLARATION_TYPES: dict[str, DeclarationType] = {
    "Major Disaster": "major_disaster",
    "Emergency": "emergency",
    "Fire Management": "fire",
    "Fire Suppression": "fire",
}

# First full years with amounts, read from the API on 2026-12-24.
FIRST_PUBLIC_ASSISTANCE = 1999
FIRST_INDIVIDUAL_ASSISTANCE = 2003
# The incident type of the COVID-19 declarations.
COVID = "Biological"

MAX_ROWS = 1_000
MAX_DISASTERS = 200

# fema.gov/about/openfema/terms-conditions, read 2026-12-24. The wording of NOTICE is
# FEMA's, and whoever uses the API has to state it. The same terms let FEMA ask for
# copies to be destroyed, so the archive does not keep these datasets.
NOTICE = (
    "This product uses the Federal Emergency Management Agency's OpenFEMA API, but is "
    "not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or "
    "analyses derived from these data after the data have been retrieved from the "
    "Agency's website(s)."
)
LICENCE = (
    "Free to use for statistics and reporting under the OpenFEMA terms "
    "(https://www.fema.gov/about/openfema/terms-conditions). They require the notice, "
    "the dataset with its version, and the date and time of access."
)
