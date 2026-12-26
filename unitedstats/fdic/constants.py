from typing import Literal, NamedTuple

BASE = "https://api.fdic.gov/banks/"
PAGE = "https://api.fdic.gov/banks/docs/"
CACHE_SECONDS = 6 * 60 * 60
# The API's own cap on rows and on groups.
MAX_ROWS = 10_000

# archive.fdic.gov/Content and Copyright and catalog.data.gov/dataset/
# fdic-bankfind-suite-api, read 2026-12-24. The API's guide says no key is required.
LICENCE = (
    "Public domain. FDIC asks for appropriate acknowledgment in any later use "
    "(https://archive.fdic.gov/Content%20and%20Copyright)."
)

THOUSANDS = "Thousands of U.S. dollars, so 1,000,000 is one billion dollars"


class Dataset(NamedTuple):
    title: str
    endpoint: str
    fields: tuple[str, ...]


# Endpoints, fields and first periods were read from the API on 2026-12-24.
BANKS = Dataset(
    "Institutions",
    "institutions",
    (
        "CERT", "NAME", "CITY", "STALP", "ACTIVE", "ASSET", "DEP", "OFFDOM", "REPDTE",
        "NAMEHCR", "REGAGNT", "ESTYMD", "ENDEFYMD",
    ),
)  # fmt: skip
FINANCIALS = Dataset(
    "Financials (Call Reports)",
    "financials",
    (
        "CERT", "NAME", "REPDTE", "ASSET", "DEP", "DEPDOM", "DEPUNA", "LNLSNET", "EQ",
        "NETINCQ", "NETINC", "ROAQ", "ROEQ", "NIMYQ", "NCLNLSR", "NTLNLSQR", "RBCT1CER",
        "OFFDOM", "NUMEMP",
    ),
)  # fmt: skip
# The same dataset, added up over banks.
INDUSTRY = Dataset(
    "Financials (Call Reports), added up over institutions",
    "financials",
    ("ASSET", "DEP", "DEPDOM", "LNLSNET", "EQ", "NETINCQ", "NETINC"),
)
HISTORY = Dataset(
    "Historical Bank Data, annual summary of commercial banks",
    "summary",
    ("YEAR", "BANKS", "BRANCHES", "ASSET", "DEP", "LNLSNET", "EQ", "NETINC"),
)
FAILURES = Dataset(
    "Bank Failures and Assistance",
    "failures",
    (
        "NAME", "CERT", "CITY", "PSTALP", "FAILDATE", "RESTYPE", "RESTYPE1", "QBFASSET",
        "QBFDEP", "COST", "COSTMOSTRECENTASOF", "BIDNAME", "COMMENTS",
    ),
)  # fmt: skip
DEPOSITS = Dataset(
    "Summary of Deposits",
    "sod",
    ("CERT", "NAMEFULL", "CNTYNAMB", "DEPSUMBR"),
)

FIRST_QUARTER = "1984-Q1"
FIRST_YEAR = 1934
FIRST_DEPOSITS_YEAR = 1994
# Losses are not complete for earlier failures.
FIRST_LOSS_YEAR = 1986
# FDIC writes a loss of 0 with this comment for Signature Bank (2023), whose loss it has
# not given. The other losses of 0 are real or older than FIRST_LOSS_YEAR.
LOSS_TO_COME = "will provide data when available"

# The Summary of Deposits has Connecticut's planning regions since 2023, though a few
# offices still carry the name of an old county.
CONNECTICUT_REGIONS_YEAR = 2023
CONNECTICUT_COUNTIES = (
    "fairfield", "hartford", "litchfield", "middlesex", "new haven", "new london",
    "tolland", "windham",
)  # fmt: skip

# What the Quarterly Banking Profile counts: insured commercial banks and savings
# institutions, without the insured U.S. branches of foreign banks (class OI). For
# the third quarter of 2026 it gives the FDIC's own 4,205 institutions and $84.8
# billion of net income.
INSURED = "INSFDIC:1 AND !(BKCLASS:OI)"

RESOLUTIONS = {
    "A/A": "assistance, the bank stayed open",
    "REP": "taken over and sold back to private owners",
    "P&A": "another bank took deposits; not recorded whether all or only insured ones",
    "PA": "another bank took insured and uninsured deposits",
    "PI": "another bank took insured deposits only",
    "IDT": "insured deposits transferred to another bank",
    "MGR": "taken over by the savings insurer FSLIC",
    "PO": "payout, the insurer paid depositors directly",
}

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "GU": "Guam",
    "PR": "Puerto Rico", "VI": "Virgin Islands",
}  # fmt: skip

Frequency = Literal["quarter", "year"]
