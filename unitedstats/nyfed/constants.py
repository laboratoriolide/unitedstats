from collections.abc import Sequence
from datetime import date
from typing import Literal, NamedTuple

API = "https://markets.newyorkfed.org/api/rates/"
PAGES = "https://www.newyorkfed.org/markets/reference-rates/"

RateId = Literal[
    "EFFR", "OBFR", "SOFR", "BGCR", "TGCR", "SOFR30", "SOFR90", "SOFR180", "SOFRINDEX"
]


# newyorkfed.org/markets/opolicy/operating_policy_150708, read 2026-12-25.
EFFR_CHANGE = date(2016, 3, 1)
EFFR_WARNING = (
    "On March 1, 2016 the New York Fed began to compute the EFFR from banks' own reports, "
    "as a volume-weighted median. Before, it was a weighted mean from brokers. A small "
    "difference across that date can come from the method."
)


def method_warnings(
    names: Sequence[str], start: date | None, end: date | None
) -> list[str]:
    crosses = (
        start is not None and start < EFFR_CHANGE and (not end or end >= EFFR_CHANGE)
    )
    return [EFFR_WARNING] if "EFFR" in names and crosses else []


class Rate(NamedTuple):
    title: str
    # Address under API, and the field of the reply that holds the value.
    path: str
    field: str
    page: str
    # First date in the API, read 2026-12-23.
    first_date: str
    units: str = "Percent"


RATES: dict[RateId, Rate] = {
    "EFFR": Rate(
        "Effective Federal Funds Rate",
        "unsecured/effr",
        "percentRate",
        "effr",
        "2000-07-03",
    ),
    "OBFR": Rate(
        "Overnight Bank Funding Rate",
        "unsecured/obfr",
        "percentRate",
        "obfr",
        "2016-03-01",
    ),
    "SOFR": Rate(
        "Secured Overnight Financing Rate",
        "secured/sofr",
        "percentRate",
        "sofr",
        "2018-04-02",
    ),
    "BGCR": Rate(
        "Broad General Collateral Rate",
        "secured/bgcr",
        "percentRate",
        "bgcr",
        "2018-04-02",
    ),
    "TGCR": Rate(
        "Tri-Party General Collateral Rate",
        "secured/tgcr",
        "percentRate",
        "tgcr",
        "2018-04-02",
    ),
    "SOFR30": Rate(
        "30-day Average SOFR",
        "secured/sofrai",
        "average30day",
        "sofr-averages-and-index",
        "2020-03-02",
    ),
    "SOFR90": Rate(
        "90-day Average SOFR",
        "secured/sofrai",
        "average90day",
        "sofr-averages-and-index",
        "2020-03-02",
    ),
    "SOFR180": Rate(
        "180-day Average SOFR",
        "secured/sofrai",
        "average180day",
        "sofr-averages-and-index",
        "2020-03-02",
    ),
    "SOFRINDEX": Rate(
        "SOFR Index",
        "secured/sofrai",
        "index",
        "sofr-averages-and-index",
        "2020-03-02",
        "Index 2018-04-02=1",
    ),
}

# Our own cap, to keep a reply readable: calendar days times rates.
MAX_RATE_DAYS = 800
# Rates come out at about 8:00 and 9:00 a.m. ET and can be revised at 2:30 p.m.
CACHE_SECONDS = 15 * 60

# newyorkfed.org/privacy/termsofuse, read 2026-12-23. The wording of NOTICE and
# COPYRIGHT is the New York Fed's; the terms allow redistribution only with them.
LICENCE = (
    "The New York Fed's Terms of Use (https://www.newyorkfed.org/privacy/termsofuse) "
    "allow copying and redistribution. Keep the notice and the copyright line of the "
    "citation wherever you publish the data."
)
NOTICE = (
    "The {names} data is subject to the Terms of Use posted at newyorkfed.org. The New "
    "York Fed is not responsible for publication of the {names} data by UnitedStats, "
    "does not sanction or endorse any particular republication, and has no liability "
    "for your use."
)
COPYRIGHT = (
    "© {year} Federal Reserve Bank of New York. Content from the New York Fed subject "
    "to the Terms of Use at newyorkfed.org."
)
