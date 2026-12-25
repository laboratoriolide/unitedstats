"""What a BLS series ID means, for the four programs whose IDs are built from codes.

- Job openings and turnover (JOLTS):   JT S 000000 00 00000 00 JO L
  adjustment, industry, state or region, area, size class, measure, level or rate
- Local area unemployment (LAUS):      LA S ST4800000000000 03
  adjustment, area, measure. A county is CN4820100000000 and is never adjusted
- Wages by occupation (OEWS):          OE U S 4800000 000000 291141 13
  adjustment, area type, area, industry, occupation, measure
- Jobs and wages by county (QCEW):    EN U 48201 1 0 5 1013
  adjustment, area, measure, size of employer (0 is all), owner, industry

The QCEW codes were confirmed with replies of the API on 2026-12-25. It has more
industries for states than the groups here, which are all it has for counties.
The other codes come from the mapping files in download.bls.gov/pub/time.series/ (jt, la and oe),
read 2026-12-23. An ID outside the parts covered here has no title: it still works with
`bls_get_series`.
"""

import re

from unitedstats.bls.counties import COUNTIES
from unitedstats.bls.occupations import OCCUPATIONS
from unitedstats.bls.series import BY_ID, Series

# The same two digits (FIPS) name a state in all three programs.
STATES = {
    "01": "Alabama",
    "02": "Alaska",
    "04": "Arizona",
    "05": "Arkansas",
    "06": "California",
    "08": "Colorado",
    "09": "Connecticut",
    "10": "Delaware",
    "11": "District of Columbia",
    "12": "Florida",
    "13": "Georgia",
    "15": "Hawaii",
    "16": "Idaho",
    "17": "Illinois",
    "18": "Indiana",
    "19": "Iowa",
    "20": "Kansas",
    "21": "Kentucky",
    "22": "Louisiana",
    "23": "Maine",
    "24": "Maryland",
    "25": "Massachusetts",
    "26": "Michigan",
    "27": "Minnesota",
    "28": "Mississippi",
    "29": "Missouri",
    "30": "Montana",
    "31": "Nebraska",
    "32": "Nevada",
    "33": "New Hampshire",
    "34": "New Jersey",
    "35": "New Mexico",
    "36": "New York",
    "37": "North Carolina",
    "38": "North Dakota",
    "39": "Ohio",
    "40": "Oklahoma",
    "41": "Oregon",
    "42": "Pennsylvania",
    "44": "Rhode Island",
    "45": "South Carolina",
    "46": "South Dakota",
    "47": "Tennessee",
    "48": "Texas",
    "49": "Utah",
    "50": "Vermont",
    "51": "Virginia",
    "53": "Washington",
    "54": "West Virginia",
    "55": "Wisconsin",
    "56": "Wyoming",
}
# In LAUS and OEWS, not in JOLTS.
PUERTO_RICO = {"72": "Puerto Rico"}
# In JOLTS only.
REGIONS = {"MW": "Midwest", "NE": "Northeast", "SO": "South", "WE": "West"}

INDUSTRIES = {
    "000000": "total nonfarm",
    "100000": "total private",
    "110099": "mining and logging",
    "230000": "construction",
    "300000": "manufacturing",
    "320000": "durable goods manufacturing",
    "340000": "nondurable goods manufacturing",
    "400000": "trade, transportation, and utilities",
    "420000": "wholesale trade",
    "440000": "retail trade",
    "480099": "transportation, warehousing, and utilities",
    "510000": "information",
    "510099": "financial activities",
    "520000": "finance and insurance",
    "530000": "real estate and rental and leasing",
    "540099": "professional and business services",
    "600000": "private education and health services",
    "610000": "private educational services",
    "620000": "health care and social assistance",
    "700000": "leisure and hospitality",
    "710000": "arts, entertainment, and recreation",
    "720000": "accommodation and food services",
    "810000": "other services",
    "900000": "government",
    "910000": "federal government",
    "920000": "state and local government",
    "923000": "state and local government education",
    "929000": "state and local government, excluding education",
}
TURNOVER = {
    "JO": "Job openings",
    "HI": "Hires",
    "TS": "Total separations",
    "QU": "Quits",
    "LD": "Layoffs and discharges",
    "OS": "Other separations",
}
LOCAL = {
    "03": ("Unemployment rate", "Percent"),
    "04": ("Unemployed people", "Persons"),
    "05": ("Employed people", "Persons"),
    "06": ("Labor force", "Persons"),
    "07": ("Employment-population ratio", "Percent"),
    "08": ("Labor force participation rate", "Percent"),
}
HOURLY, ANNUAL = "Dollars per hour", "Dollars per year"
WAGES = {
    "01": ("Employment", "Persons"),
    "02": ("Employment, relative standard error", "Percent"),
    "03": ("Mean hourly wage", HOURLY),
    "04": ("Mean annual wage", ANNUAL),
    "05": ("Mean wage, relative standard error", "Percent"),
    "06": ("Hourly wage, 10th percentile", HOURLY),
    "07": ("Hourly wage, 25th percentile", HOURLY),
    "08": ("Median hourly wage", HOURLY),
    "09": ("Hourly wage, 75th percentile", HOURLY),
    "10": ("Hourly wage, 90th percentile", HOURLY),
    "11": ("Annual wage, 10th percentile", ANNUAL),
    "12": ("Annual wage, 25th percentile", ANNUAL),
    "13": ("Median annual wage", ANNUAL),
    "14": ("Annual wage, 75th percentile", ANNUAL),
    "15": ("Annual wage, 90th percentile", ANNUAL),
    "16": ("Employment per 1,000 jobs", "Jobs per 1,000"),
    "17": ("Location quotient", "Ratio to the national share"),
}

JOBS, ESTABLISHMENTS, PAYROLL, WEEKLY_WAGE, ANNUAL_PAY = "12345"
COUNTY_JOBS = {
    JOBS: ("Jobs", "Jobs", "monthly"),
    ESTABLISHMENTS: ("Establishments", "Establishments", "quarterly"),
    PAYROLL: ("Total wages paid", "Thousands of dollars", "quarterly"),
    WEEKLY_WAGE: ("Average weekly wage", "Dollars per week", "quarterly"),
    ANNUAL_PAY: ("Average annual pay", "Dollars per year", "annual"),
}
# Owner and industry. Counties have the industry groups for private employers only.
ALL_JOBS, PRIVATE = "010", "510"
SECTORS = {
    ALL_JOBS: "",
    PRIVATE: "private employers",
    "110": "federal government",
    "210": "state government",
    "310": "local government",
    "5101": "private goods-producing industries",
    "5102": "private service-providing industries",
    "51011": "private natural resources and mining",
    "51012": "private construction",
    "51013": "private manufacturing",
    "51021": "private trade, transportation, and utilities",
    "51022": "private information",
    "51023": "private financial activities",
    "51024": "private professional and business services",
    "51025": "private education and health services",
    "51026": "private leisure and hospitality",
    "51027": "private other services",
    "51029": "private, industry not classified",
}

COUNTY_JOBS_ID = re.compile(r"ENU(US000|\d{5})([1-5])0(\d{3,5})")
TURNOVER_ID = re.compile(r"JT([SU])(\d{6})(\d\d|MW|NE|SO|WE)0000000([A-Z]{2})([LR])")
LOCAL_ID = re.compile(r"LA([SU])ST(\d\d)0{11}(\d\d)")
# Counties have no participation rate and no employment-population ratio.
COUNTY_LOCAL_ID = re.compile(r"LAUCN(\d{5})0{8}(0[3-6])")
WAGES_ID = re.compile(r"OEU(?:N00|S(\d\d))0{11}(\d{6})(\d\d)")


def turnover_id(
    measure: str, unit: str, *, industry: str = "000000", place: str = "00"
) -> str:
    """`unit` is L for the level in thousands or R for the rate."""
    return f"JTS{industry}{place}0000000{measure}{unit}"


def local_id(measure: str, state: str) -> str:
    return f"LASST{state}{'0' * 11}{measure}"


def county_local_id(measure: str, area: str) -> str:
    """`area` is five digits: a county, or a state followed by 000."""
    if area[2:] == "000":
        return f"LAUST{area[:2]}{'0' * 11}{measure}"
    return f"LAUCN{area}{'0' * 8}{measure}"


def wages_id(measure: str, occupation: str, state: str | None = None) -> str:
    area = f"S{state}" if state else "N00"
    return f"OEU{area}{'0' * 11}{occupation.replace('-', '')}{measure}"


def county_jobs_id(measure: str, area: str, sector: str = ALL_JOBS) -> str:
    """`area` is five digits: a county, or a state followed by 000."""
    return f"ENU{area}{measure}0{sector}"


def area_name(area: str) -> str | None:
    """'48201' -> 'Harris County, Texas'."""
    if area == "US000":
        return "United States"
    state = (STATES | PUERTO_RICO).get(area[:2])
    if state is None or area[2:] == "000" or area == "11001":
        return state
    return f"{COUNTIES[area]}, {state}" if area in COUNTIES else None


def county_of(series_id: str) -> str | None:
    """The place of a series on jobs, wages or unemployment by county."""
    match = COUNTY_JOBS_ID.fullmatch(series_id) or COUNTY_LOCAL_ID.fullmatch(series_id)
    return area_name(match[1]) if match else None


def _county_jobs(series_id: str) -> Series | None:
    match = COUNTY_JOBS_ID.fullmatch(series_id)
    if match is None:
        return None
    area, measure, sector = match.groups()
    name = area_name(area)
    if name is None or sector not in SECTORS:
        return None
    label, units, frequency = COUNTY_JOBS[measure]
    what = f", {SECTORS[sector]}" if SECTORS[sector] else ""
    return Series(series_id, f"{label}{what}, {name}", units, frequency, False, "")


def _turnover(series_id: str) -> Series | None:
    match = TURNOVER_ID.fullmatch(series_id)
    if match is None:
        return None
    adjustment, industry, place, measure, unit = match.groups()
    places = {"00": "", **STATES, **REGIONS}
    if industry not in INDUSTRIES or place not in places or measure not in TURNOVER:
        return None
    rate = " rate" if unit == "R" else ""
    where = f", {places[place]}" if places[place] else ""
    return Series(
        series_id,
        f"{TURNOVER[measure]}{rate}, {INDUSTRIES[industry]}{where}",
        "Percent" if rate else "Thousands",
        "monthly",
        adjustment == "S",
        "",
    )


def former_connecticut_county(area: str) -> bool:
    """Its codes end below 100, and those of the planning regions do not."""
    return area.startswith("090")


def _county_local(series_id: str) -> Series | None:
    match = COUNTY_LOCAL_ID.fullmatch(series_id)
    name = area_name(match[1]) if match else None
    # The other programs have the former counties of Connecticut, and this one does not.
    if match is None or name is None or former_connecticut_county(match[1]):
        return None
    label, units = LOCAL[match[2]]
    return Series(series_id, f"{label}, {name}", units, "monthly", False, "")


def _local(series_id: str) -> Series | None:
    match = LOCAL_ID.fullmatch(series_id)
    if match is None:
        return None
    adjustment, state, measure = match.groups()
    name = (STATES | PUERTO_RICO).get(state)
    if name is None or measure not in LOCAL:
        return None
    label, units = LOCAL[measure]
    return Series(
        series_id, f"{label}, {name}", units, "monthly", adjustment == "S", ""
    )


def _wages(series_id: str) -> Series | None:
    match = WAGES_ID.fullmatch(series_id)
    if match is None:
        return None
    state, code, measure = match.groups()
    occupation = OCCUPATIONS.get(f"{code[:2]}-{code[2:]}")
    place = (STATES | PUERTO_RICO).get(state) if state else "United States"
    if occupation is None or place is None or measure not in WAGES:
        return None
    label, units = WAGES[measure]
    # Yearly estimates, so seasonal adjustment does not apply.
    return Series(
        series_id,
        f"{label}, {occupation}, {place}, May estimate",
        units,
        "annual",
        None,
        "",
    )


def describe(series_id: str) -> Series | None:
    """Title, units and adjustment of a series, or None if this server lacks them."""
    return (
        BY_ID.get(series_id)
        or _turnover(series_id)
        or _local(series_id)
        or _county_local(series_id)
        or _wages(series_id)
        or _county_jobs(series_id)
    )
