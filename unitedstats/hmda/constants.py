from typing import Literal

from unitedstats.irs.constants import POSTAL

BASE = "https://ffiec.cfpb.gov/v2/data-browser-api/view"
PAGE = "https://ffiec.cfpb.gov/data-browser/"

# consumerfinance.gov/privacy/website-privacy-policy, "Legal notices", read 2026-12-25.
# The API's own site has no other terms, and its robots.txt disallows nothing.
LICENCE = (
    "Public domain. The CFPB asks to be cited as the source "
    "(https://www.consumerfinance.gov/privacy/website-privacy-policy/)."
)

FIRST_YEAR = 2018
# Lenders can correct a year's reports for three years. Its final version comes out in
# June of the fourth: 2022's did in June 2026.
YEARS_TO_FINAL = 4
MAX_REQUESTS = 52

NATION = "United States"
# Those in "all states". The territories are read by name.
STATES = {code: name for name, code in POSTAL.items()}
PLACES = STATES | {"PR": "Puerto Rico", "GU": "Guam", "VI": "Virgin Islands"}

# What happened to an application, as the API numbers it. Left out: 6 is a loan bought
# from another lender, and 7 and 8 are requests for preapproval.
ACTIONS = {
    "1": "originated",
    "2": "approved_not_accepted",
    "3": "denied",
    "4": "withdrawn",
    "5": "incomplete",
}

Group = Literal["loan_purpose", "loan_type", "race", "ethnicity", "sex"]
# The API's name for each, and its values with the names given here. All of them were
# read from its answers on 2026-12-25, and in each group they add up to the total.
GROUPS: dict[Group, tuple[str, dict[str, str]]] = {
    "loan_purpose": (
        "loan_purposes",
        {
            "1": "Home purchase",
            "31": "Refinancing without cash out",
            "32": "Cash-out refinancing",
            "2": "Home improvement",
            "4": "Other purpose",
            "5": "Not applicable",
        },
    ),
    "loan_type": (
        "loan_types",
        {"1": "Conventional", "2": "FHA", "3": "VA", "4": "USDA (RHS or FSA)"},
    ),
    "race": (
        "races",
        {
            name: name
            for name in (
                "White",
                "Black or African American",
                "Asian",
                "American Indian or Alaska Native",
                "Native Hawaiian or Other Pacific Islander",
                "2 or more minority races",
                "Joint",
                "Free Form Text Only",
                "Race Not Available",
            )
        },
    ),
    "ethnicity": (
        "ethnicities",
        {
            name: name
            for name in (
                "Hispanic or Latino",
                "Not Hispanic or Latino",
                "Joint",
                "Free Form Text Only",
                "Ethnicity Not Available",
            )
        },
    ),
    "sex": (
        "sexes",
        {name: name for name in ("Male", "Female", "Joint", "Sex Not Available")},
    ),
}
