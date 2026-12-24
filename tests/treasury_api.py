"""A small stand-in for the Fiscal Data API, with rows copied from the real one.

It applies the filter, the sort and the page size of a request, because the tools and
the scripts rely on Treasury doing so.
"""

from unitedstats.treasury import constants


def _rows(dataset, text):
    """One row per line, in the order of the dataset's fields. '-' is a missing value."""
    return [
        dict(
            zip(
                dataset.fields,
                ["null" if v == "-" else v for v in line.split("|")],
                strict=True,
            )
        )
        for line in text.strip().splitlines()
    ]


DATA = {
    constants.DEBT_DAILY.endpoint: _rows(
        constants.DEBT_DAILY,
        """
2005-03-29|-|-|7790295209638.08
2005-03-30|0.00|0.00|7786606686259.96
2005-03-31|4572715640119.20|3204223407550.94|7776939047670.14
2005-04-04|4597839825974.99|3182942622091.82|7780782448066.81
2005-04-05|4598953967857.68|3183862578494.61|7782816546352.29
""",
    ),
    constants.DEBT_YEARLY.endpoint: _rows(
        constants.DEBT_YEARLY,
        """
1842-01-01|13594480.73
1843-01-01|20201226.27
1843-07-01|32742922.00
2025-09-30|37637553494935.61
2026-09-30|40171825101340.31
""",
    ),
    # Shortened: two months a year. The two statements disagree on fiscal 2026.
    constants.BUDGET.endpoint: _rows(
        constants.BUDGET,
        """
2026-10-31|1|FY 2026|SL|1|-|-|-
2026-10-31|2|October|MTH|1.1|404371348973.70|688704092972.07|284332743998.37
2026-10-31|13|September|MTH|1.12|557875665871.01|584871754305.95|26996088434.94
2026-10-31|14|Year-to-Date|SL|1.13|5403327905593.58|7395896871278.93|1992568965685.35
2026-10-31|15|FY 2027|SL|2|-|-|-
2026-10-31|16|October|MTH|2.1|368940118602.77|773003666480.36|404063547877.59
2026-10-31|17|Year-to-Date|SL|2.2|368940118602.77|773003666480.36|404063547877.59
2026-11-30|1|FY 2026|SL|1|-|-|-
2026-11-30|2|October|MTH|1.1|404371348973.70|688704092972.07|284332743998.37
2026-11-30|13|September|MTH|1.12|557875665871.01|580628560692.96|22752894821.95
2026-11-30|14|Year-to-Date|SL|1.13|5403327905593.58|7391653677665.93|1988325772072.35
2026-11-30|15|FY 2027|SL|2|-|-|-
2026-11-30|16|October|MTH|2.1|368940118602.77|773003666480.36|404063547877.59
2026-11-30|17|November|MTH|2.2|357099467245.91|539677165722.83|182577698476.92
2026-11-30|18|Year-to-Date|SL|2.3|726039585848.68|1312680832203.19|586641246354.51
""",
    ),
    constants.BREAKDOWN.endpoint: _rows(
        constants.BREAKDOWN,
        """
2015-03-31|1|Receipts|S|-|-|-
2015-03-31|2|Individual Income Taxes|D|85972954750.67|641433957920.53|584914420463.17
2015-03-31|12|Total|T|234187337903.69|1419800034926.95|1322613057399.68
2015-03-31|13|Net Outlays|S|-|-|-
2015-03-31|31|Net Interest|D|15732844446.11|106829193889.51|117724902320.65
2015-03-31|33|Total|T|287097397834.05|1859272661803.19|1735879018742.15
2026-11-30|1|Receipts|S|-|-|-
2026-11-30|2|Individual Income Taxes|D|179598175687.10|365974521975.26|363910603342.52
2026-11-30|4|Social Insurance and Retirement Receipts:|S|-|-|-
2026-11-30|10|Customs Duties|D|19903224272.34|39120452732.52|62109453102.17
2026-11-30|12|Total|T|357099467245.91|726039585848.68|740373069130.68
2026-11-30|13|Net Outlays|S|-|-|-
2026-11-30|31|Net Interest|D|107122909496.87|210198965803.14|178723733498.12
2026-11-30|33|Total|T|539677165722.83|1312680832203.19|1197982988251.97
""",
    ),
    constants.RATES.endpoint: _rows(
        constants.RATES,
        """
2026-10-31|1|Marketable|Treasury Bills|4.014
2026-10-31|2|Marketable|Treasury Notes|3.399
2026-11-30|1|Marketable|Treasury Bills|4.101
2026-11-30|2|Marketable|Treasury Notes|3.451
2026-11-30|16|Interest-bearing Debt|Total Interest-bearing Debt|3.627
""",
    ),
    # Two lines a month. September 2026 is made up, to close a fiscal year.
    constants.INTEREST.endpoint: _rows(
        constants.INTEREST,
        f"""
2026-09-30|1|{constants.PUBLIC_ISSUES}|40000000000.10|500000000000.20
2026-09-30|37|{constants.GOVERNMENT_ACCOUNTS}|10000000000.10|200000000000.20
2026-10-31|1|{constants.PUBLIC_ISSUES}|45766318454.04|45766318454.04
2026-10-31|37|{constants.GOVERNMENT_ACCOUNTS}|9805415808.38|9805415808.38
2026-11-30|1|{constants.PUBLIC_ISSUES}|45006031484.36|90772349938.40
2026-11-30|37|{constants.GOVERNMENT_ACCOUNTS}|13946006267.87|23751422076.25
""",
    ),
}


def _keeps(row, condition):
    field, operator, value = condition.split(":", 2)
    if operator == "in":
        return row[field] in value.strip("()").split(",")
    return {
        "gte": row[field] >= value,
        "lte": row[field] <= value,
    }[operator]


def answer(endpoint, params):
    rows = DATA[endpoint]
    query = params.get("filter", "")
    # Commas also separate the values of `in`, which is always used alone.
    for condition in [query] if ":in:" in query else query.split(","):
        rows = [r for r in rows if not condition or _keeps(r, condition)]
    for key in reversed(params["sort"].split(",")):
        name = key.lstrip("-")
        rows = sorted(
            rows,
            key=lambda r: int(r[name]) if name == "src_line_nbr" else r[name],
            reverse=key.startswith("-"),
        )
    page = rows[: int(params["page[size]"])]
    fields = params["fields"].split(",")
    return {
        "data": [{f: r[f] for f in fields} for r in page],
        "meta": {"count": len(page), "total-count": len(rows)},
    }
