"""A small stand-in for the FDIC API, with rows copied from the real one.

Each reply is keyed by the endpoint and the filters or name of the request, so a test
fails if a tool asks for something else. Replies are shortened: totals are of the
rows kept here.
"""

import re

_FINANCIALS = [
    # cert, name, quarter, assets, deposits, uninsured, net income, year to date
    (628, "JPMORGAN CHASE BANK NA", "20260930", 4174631000, 2901316000, 1436864000,
     13150000, 44485000),
    (628, "JPMORGAN CHASE BANK NA", "20260630", 4091315000, 2820284000, 1392514000,
     17361000, 31335000),
    (628, "JPMORGAN CHASE BANK NA", "19840331", 1000, 900, None, 5, 5),
    (24735, "SILICON VALLEY BANK", "20221231", 209026000, 175378000, 151592000,
     417000, 1500000),
    # A small bank, which does not report its uninsured deposits.
    (2208, "FIRST NORTHERN BANK OF WY", "20260930", 996698, 890091, 0, 3444, 8946),
]  # fmt: skip


def _financials():
    return [
        {
            "CERT": cert, "NAME": name, "REPDTE": day, "ASSET": assets, "DEP": deposits,
            "DEPDOM": deposits, "DEPUNA": uninsured, "LNLSNET": 10, "EQ": 20,
            "NETINCQ": income, "NETINC": to_date, "ROAQ": 1.27, "ROEQ": 15,
            "NIMYQ": 2.9, "NCLNLSR": 0.7587921511465211, "NTLNLSQR": -0.01,
            "RBCT1CER": None if day < "2015" else 14.19, "OFFDOM": 5205,
            "NUMEMP": 228342, "ID": f"{cert}_{day}",
        }
        for cert, name, day, assets, deposits, uninsured, income, to_date in _FINANCIALS
    ]  # fmt: skip


def _group(day, count, assets, income, to_date):
    return {
        "REPDTE": day, "count": count, "sum_ASSET": assets, "sum_DEP": 20722450287,
        "sum_DEPDOM": 18970681634, "sum_LNLSNET": 13712485600, "sum_EQ": 2624822231,
        "sum_NETINCQ": income, "sum_NETINC": to_date,
    }  # fmt: skip


INDUSTRY = [
    _group("20251231", 4338, 25257188291, 77000000, 295000000),
    _group("20260630", 4239, 26462374561, 90128166, 170541790),
    _group("20260930", 4205, 26649717880, 84827134, 255000000),
]


def _year(year, banks, branches, assets, deposits, loans, equity, income):
    return {
        "YEAR": year, "BANKS": banks, "BRANCHES": branches, "ASSET": assets,
        "DEP": deposits, "LNLSNET": loans, "EQ": equity, "NETINC": income,
        "ID": f"CB_{year}_USA",
    }  # fmt: skip


HISTORY = [
    _year("1934", 14146, 0, 46448076, 39015142, 14614000, 0, -357000),
    _year("1935", 14125, 3112, 50925635, 44147311, 14719000, 0, 174000),
    _year("2025", 3806, 69167, 24067204474, 19100067239, 12587638115, 2478895967,
          282555198),
]  # fmt: skip


def _failure(
    name, cert, state, day, kind, how, assets, deposits, cost, buyer, comments=""
):
    return {
        "NAME": name, "CERT": cert, "CITY": "SOMEWHERE", "PSTALP": state,
        "FAILDATE": day, "RESTYPE": kind, "RESTYPE1": how, "QBFASSET": assets,
        "QBFDEP": deposits, "COST": cost, "BIDNAME": buyer,
        "COSTMOSTRECENTASOF": "2026-09-30" if cost is not None else "",
        "COMMENTS": comments,
    }  # fmt: skip


FAILURES = [
    _failure("BANK OF AMERICA TRUST CO.", None, "PA", "4/19/1934", "FAILURE", "PO",
             1435, 1064, None, "0"),
    _failure("CITIBANK", 7213, "NV", "11/23/2008", "ASSISTANCE", "A/A",
             1207007000, 780000000, 0, ""),
    # Two banks of one name failed on one day. The amounts are made up.
    _failure("VALLEY BANK", 21793, "FL", "6/20/2014", "FAILURE", "PA", 2, 2, 2, "B"),
    _failure("VALLEY BANK", 10450, "IL", "6/20/2014", "FAILURE", "PA", 1, 1, 1, "A"),
    _failure("SILICON VALLEY BANK", 24735, "CA", "3/10/2023", "FAILURE", "PA",
             209026000, 175378000, 18609445.971, "FIRST-CITIZENS BANK & TRUST COMPANY",
             "LCT not performed.  DRR will provide data when available."),
    _failure("SIGNATURE BANK", 57053, "NY", "3/12/2023", "FAILURE", "PA",
             110363650, 88612911, 0, "FLAGSTAR BANK, N.A.",
             "LCT not performed.  DRR will provide data when available."),
    _failure("NANO BANC", 58590, "CA", "9/25/2026", "FAILURE", "PA",
             736172, 685846, 114106, "SUNWEST BANK"),
    _failure("UNITED FIDELITY BANK FSB", 29566, "IN", "11/27/2026", "FAILURE", "PA",
             5915451, 5369687, None, "FIRST-CITIZENS BANK&TRUST CO"),
]  # fmt: skip


def _branch(cert, name, county, deposits):
    return {"CERT": cert, "NAMEFULL": name, "CNTYNAMB": county, "DEPSUMBR": deposits}


# The deposits are made up.
BRANCHES = [
    _branch(628, "JPMorgan Chase Bank, National Association", "Fairfax", 100),
    _branch(3511, "Wells Fargo Bank, National Association", "Fairfax", 150),
    _branch(628, "JPMorgan Chase Bank, National Association", "Fairfax", 250),
    _branch(35, "AuburnBank", "Fairfax", None),
    _branch(3511, "Wells Fargo Bank, National Association", "Fairfax (City)", 500),
]

# One office still has the name of an old county, as in the real reply.
CONNECTICUT = [
    _branch(628, "JPMorgan Chase Bank, National Association", "Capitol", 100),
    _branch(3511, "Wells Fargo Bank, National Association", "Fairfield", 0),
]


def _bank(cert, name, assets, state="SD", active=1, closed="12/31/9999"):
    return {
        "CERT": cert, "NAME": name, "CITY": "Sioux Falls", "STALP": state,
        "ACTIVE": active, "ASSET": assets, "DEP": 1, "OFFDOM": 1,
        "REPDTE": "09/30/2026" if active else "12/31/2022", "NAMEHCR": "",
        "REGAGNT": "OCC", "ESTYMD": "01/01/1870", "ENDEFYMD": closed,
    }  # fmt: skip


# In the order in which the API sends them for "wells fargo bank".
BANKS = [
    _bank(27389, "Wells Fargo National Bank West", 8640974, "NV"),
    _bank(5146, "Wells Fargo Bank South Central, National Association", 2541566, "TX"),
    _bank(3511, "Wells Fargo Bank, National Association", 1914653000),
    _bank(628, "JPMorgan Chase Bank, National Association", 4174631000, "OH"),
]
CLOSED = _bank(24735, "Silicon Valley Bank", 209026000, "CA", 0, "03/10/2023")


def _in_range(filters, field, value):
    found = re.search(rf"{field}:\[(\S+) TO (\S+)\]", filters)
    if not found:
        return True
    low, high = found.groups()
    return (low == "*" or low <= value) and (high == "*" or value <= high)


def _find(endpoint, params):
    filters = params.get("filters", "")
    if endpoint == "financials" and "agg_by" in params:
        assert filters.startswith("INSFDIC:1 AND !(BKCLASS:OI)")
        assert params["agg_by"] == "REPDTE" and params["limit"] == "1"
        if "STALP:" in filters and "STALP:TX" not in filters:
            return []
        return [r for r in INDUSTRY if _in_range(filters, "REPDTE", r["REPDTE"])]
    if endpoint == "financials":
        certs = {int(c) for c in re.findall(r"CERT:(\d+)", filters)}
        return [
            r
            for r in _financials()
            if r["CERT"] in certs and _in_range(filters, "REPDTE", r["REPDTE"])
        ]
    if endpoint == "summary":
        assert filters.startswith("CB_SI:CB AND STALP:USA")
        return [r for r in HISTORY if _in_range(filters, "YEAR", r["YEAR"])]
    if endpoint == "failures":
        return [
            r
            for r in FAILURES
            if _in_range(filters, "FAILYR", r["FAILDATE"][-4:])
            and ("RESTYPE:" not in filters or r["RESTYPE"] == "FAILURE")
            and ("PSTALP:" not in filters or f"PSTALP:{r['PSTALP']}" in filters)
        ]
    if endpoint == "sod":
        if filters == "YEAR:2026 AND STALPBR:CT":
            return CONNECTICUT
        return BRANCHES if filters == "YEAR:2026 AND STALPBR:VA" else []
    assert endpoint == "institutions"
    if "search" in params:
        words = params["search"].removeprefix("NAME:").split()
        banks = BANKS if "ACTIVE:1" in filters else [*BANKS, CLOSED]
        return [b for b in banks if words[0] in b["NAME"].lower()]
    assert params["sort_by"] == "ASSET" and params["sort_order"] == "DESC"
    return sorted(BANKS, key=lambda b: -b["ASSET"])


def answer(endpoint, params):
    rows = _find(endpoint, params)
    grouped = "agg_by" in params
    total = sum(r["count"] for r in rows) if grouped else len(rows)
    if not grouped:
        rows = rows[: int(params["limit"])]
    return {
        "meta": {"total": total, "index": {"createTimestamp": "2026-11-19T16:41:28Z"}},
        "data": [{"data": row, "score": 0} for row in rows],
        "totals": {"count": total},
    }
