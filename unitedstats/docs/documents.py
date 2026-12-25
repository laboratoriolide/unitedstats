"""Every document the search covers, and the BLS pages it can only point to.

Addresses read on the agencies' pages on 2026-12-24. These have a year or an edition
in them and need a yearly look: ACS definitions and accuracy (new each September),
population methods (new each December).
"""

from typing import Literal, NamedTuple

from unitedstats.census.constants import LICENCE as CENSUS_LICENCE
from unitedstats.fhfa.constants import LICENCE as FHFA_LICENCE
from unitedstats.fhfa.constants import NOTICE as FHFA_NOTICE
from unitedstats.frb.constants import AGENCY as FRB
from unitedstats.frb.constants import LICENCE as FRB_LICENCE

Agency = Literal["census", "bea", "frb", "fhfa", "bls"]

AGENCIES: dict[Agency, str] = {
    "census": "U.S. Census Bureau",
    "bea": "U.S. Bureau of Economic Analysis",
    "frb": FRB,
    "fhfa": "Federal Housing Finance Agency",
    "bls": "U.S. Bureau of Labor Statistics",
}


class Document(NamedTuple):
    # Permanent: section IDs start with it.
    doc_id: str
    agency: Agency
    title: str
    # Read in this order, as one document. Those ending in .pdf are read as PDF.
    urls: tuple[str, ...]
    licence: str | None = None
    notice: str | None = None


class Pointer(NamedTuple):
    """A page that a person can open and this server cannot read."""

    title: str
    url: str
    topics: str


# bea.gov/help/faq/147, read 2026-12-24.
_BEA_LICENCE = (
    "Free to reuse without permission. BEA asks to be cited: 'Source: U.S. Bureau of "
    "Economic Analysis'. A citation must not suggest that BEA endorses a product."
)
_ACS = "https://www2.census.gov/programs-surveys/acs/tech_docs"
_CPS = "https://www.census.gov/programs-surveys/cps/technical-documentation"
_POPULATION = (
    "https://www2.census.gov/programs-surveys/popest/technical-documentation/"
    "methodology/2020-2026"
)
_NIPA = "https://www.bea.gov/resources/methodologies/nipa-handbook/pdf"

DOCUMENTS: tuple[Document, ...] = (
    Document(
        "census-acs-definitions",
        "census",
        "American Community Survey 2025 Subject Definitions",
        (f"{_ACS}/subject_definitions/2025_ACSSubjectDefinitions.pdf",),
        CENSUS_LICENCE,
    ),
    Document(
        "census-acs-accuracy",
        "census",
        "American Community Survey Accuracy of the Data (2025)",
        (f"{_ACS}/accuracy/ACS_Accuracy_of_Data_2025.pdf",),
        CENSUS_LICENCE,
    ),
    Document(
        "census-cps-definitions",
        "census",
        "Current Population Survey Subject Definitions",
        (f"{_CPS}/subject-definitions.html",),
        CENSUS_LICENCE,
    ),
    Document(
        "census-population-methods",
        "census",
        "Population Estimates Methodology Statement, Vintage 2026",
        (f"{_POPULATION}/methods-statement-v2026.pdf",),
        CENSUS_LICENCE,
    ),
    Document(
        "census-trade-definitions",
        "census",
        "Foreign Trade Definitions",
        ("https://www.census.gov/foreign-trade/reference/definitions/index.html",),
        CENSUS_LICENCE,
    ),
    Document(
        "bea-glossary",
        "bea",
        "BEA Glossary",
        tuple(f"https://www.bea.gov/help/glossary?page={n}" for n in range(9)),
        _BEA_LICENCE,
    ),
    Document(
        "bea-nipa-handbook",
        "bea",
        "NIPA Handbook: Concepts and Methods of the U.S. National Income and Product "
        "Accounts",
        tuple(f"{_NIPA}/chapter-{n:02}.pdf" for n in range(1, 15)),
        _BEA_LICENCE,
    ),
    Document(
        "frb-g17-methods",
        "frb",
        "Industrial Production and Capacity Utilization: Methodology",
        tuple(
            f"https://www.federalreserve.gov/releases/g17/Meth/{page}.htm"
            for page in ("MethIP", "MethCap", "MethSum")
        ),
        FRB_LICENCE,
    ),
    Document(
        "frb-g19-about",
        "frb",
        "About the G.19 Consumer Credit Release",
        ("https://www.federalreserve.gov/releases/g19/about.htm",),
        FRB_LICENCE,
    ),
    Document(
        "fhfa-hpi-faq",
        "fhfa",
        "FHFA House Price Index Frequently Asked Questions",
        ("https://www.fhfa.gov/faqs/hpi",),
        FHFA_LICENCE,
        FHFA_NOTICE,
    ),
)
BY_ID = {document.doc_id: document for document in DOCUMENTS}


def _handbook(folder: str, title: str, topics: str) -> Pointer:
    return Pointer(
        f"BLS Handbook of Methods: {title}",
        f"https://www.bls.gov/opub/hom/{folder}/home.htm",
        topics,
    )


# BLS refuses cloud machines on its website, so its handbook is not copied. The words
# are ours, to find the right chapter.
POINTERS: tuple[Pointer, ...] = (
    Pointer(
        "BLS Handbook of Methods: Glossary",
        "https://www.bls.gov/opub/hom/glossary.htm",
        "labor statistics terms",
    ),
    _handbook(
        "cps",
        "Current Population Survey",
        "unemployment rate unemployed employed labor force participation household "
        "survey discouraged workers part time looking for work",
    ),
    _handbook(
        "ces",
        "Current Employment Statistics, National",
        "payroll jobs nonfarm employment establishment survey average hourly earnings "
        "weekly hours benchmark birth death model",
    ),
    _handbook(
        "sae",
        "Current Employment Statistics, State and Metro Area",
        "payroll jobs nonfarm employment by state metropolitan area",
    ),
    _handbook(
        "lau",
        "Local Area Unemployment Statistics",
        "unemployment rate by state county city local",
    ),
    _handbook(
        "jlt",
        "Job Openings and Labor Turnover Survey",
        "jolts job openings hires quits layoffs separations vacancies",
    ),
    _handbook(
        "oews",
        "Occupational Employment and Wage Statistics",
        "wages by occupation median wage salary",
    ),
    _handbook(
        "cew",
        "Quarterly Census of Employment and Wages",
        "qcew county employment wages unemployment insurance",
    ),
    _handbook("bdm", "Business Employment Dynamics", "job gains losses openings"),
    _handbook("emp", "Employment Projections", "projected jobs growth outlook"),
    _handbook("atus", "American Time Use Survey", "time use hours per day housework"),
    _handbook("nls", "National Longitudinal Surveys", "cohort longitudinal youth"),
    _handbook(
        "cpi",
        "Consumer Price Index",
        "cpi inflation consumer prices core shelter owners equivalent rent basket",
    ),
    _handbook("ppi", "Producer Price Indexes", "ppi producer wholesale prices"),
    _handbook("ipp", "International Price Program", "import export price index"),
    _handbook(
        "cex",
        "Consumer Expenditures and Income",
        "consumer expenditure survey household spending budget",
    ),
    _handbook("eci", "Employment Cost Index", "eci labor cost wages compensation"),
    _handbook(
        "ecec",
        "Employer Costs for Employee Compensation",
        "benefits cost per hour compensation",
    ),
    _handbook("eb", "Employee Benefits", "health insurance retirement paid leave"),
    _handbook(
        "opt",
        "Office of Productivity and Technology",
        "productivity output per hour unit labor costs multifactor",
    ),
    _handbook(
        "cfoi", "Census of Fatal Occupational Injuries", "workplace deaths fatal"
    ),
    _handbook(
        "soii",
        "Survey of Occupational Injuries and Illnesses",
        "workplace injuries illnesses",
    ),
    _handbook("ors", "Occupational Requirements Survey", "physical demands of jobs"),
    _handbook("wsp", "Work Stoppages", "strikes lockouts"),
)
