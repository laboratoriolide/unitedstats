"""A small stand-in for the USAspending API, with figures copied from the real one.

It keeps the periods and the places of a request, and answers zero for a name it does not
know, as the real one does.
"""

from datetime import date

FIELDS = (
    "aggregated_amount",
    "Contract_Obligations",
    "Direct_Obligations",
    "Grant_Obligations",
    "Idv_Obligations",
    "Loan_Obligations",
    "Other_Obligations",
)
# Read on 2026-12-24.
ALL = {
    "2012": (3863345452555.57, 513996447097.39, 1519703502414.35, 542429440270.72,
             6262897548.85, -162069892.22, 1281115235116.48),
    "2025": (5316393877248.31, 778965511508.37, 3251417366618.32, 1245109069735.84,
             14086036638.26, 501041494.53, 26314851252.99),
}  # fmt: skip
ECUADOR = {
    "2008": (45908754.91, 45690302.91, 0, 218452.0, 0, 0, 0),
    "2020": (142037984.1, 26202595.82, 50615806.53, 36279233.25, 0, -17467202.5,
             46407551.0),
}  # fmt: skip
# Fiscal 2027, awards to recipients located in Ecuador.
MONTHS = {
    "1": (-44967066.5, -2038.5, 5034972.0, 0.0, 0, 0, -50000000.0),
    "2": (5138170.23, 92859.69, 5054443.0, -9132.46, 0, 0, 0),
    "3": (150250.0, 150250.0, 0, 0, 0, 0, 0),
}
AGENCIES = [
    ("SSA", "Social Security Administration", 48816222.0),
    ("USAID", "Agency for International Development", 33365141.4),
    ("DOS", "Department of State", 23462937.0),
    ("DOL", "Department of Labor", 0.0),
]
# The real reply is in no order, and has a row without a country.
COUNTRIES = [
    ("USA", "United States", 5246146046899.67),
    ("ECU", "Ecuador", 124796927.93),
    ("", None, -1430394.05),
    ("MOZ", "Mozambique", -1182437087.72),
    ("JPN", "Japan", 5056762774.76),
]


def _row(time, values):
    return dict(zip(FIELDS, values, strict=True)) | {"time_period": time}


def _over_time(body):
    filters = body["filters"]
    period = filters["time_period"][0]
    first = int(period["start_date"][:4]) + 1
    end = date.fromisoformat(period["end_date"])
    last = end.year + (end.month >= 10)
    if body["group"] == "month":
        return [_row({"fiscal_year": "2027", "month": m}, v) for m, v in MONTHS.items()]
    if body["group"] == "quarter":
        values = [sum(column) for column in zip(*MONTHS.values(), strict=True)]
        return [_row({"fiscal_year": "2027", "quarter": "1"}, values)]
    places = filters.get("place_of_performance_locations")
    data = ECUADOR if places == [{"country": "ECU"}] else {} if places else ALL
    return [
        _row({"fiscal_year": str(y)}, data.get(str(y), (0,) * 7))
        for y in range(first, last + 1)
    ]


def answer(path, body):
    if path == "spending_over_time/":
        return {"group": body["group"], "results": _over_time(body)}
    if path == "spending_by_category/awarding_agency/":
        return {
            "results": [
                {"id": 1, "code": c, "name": n, "amount": a, "total_outlays": None}
                for c, n, a in AGENCIES
            ],
            "page_metadata": {"page": 1, "hasNext": False},
        }
    assert path == "spending_by_geography/"
    return {
        "geo_layer": body["geo_layer"],
        "results": [
            {"shape_code": c, "display_name": n, "aggregated_amount": a}
            for c, n, a in COUNTRIES
        ],
    }
