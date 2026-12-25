"""Lines copied on 2026-12-24 from the ERS pages and files, in their layout."""

import io
import zipfile

from openpyxl import Workbook


def _item(title, links, updated, next_update):
    anchors = " | ".join(
        f'<a class="usa-link usa-link--external" href="{link}" target="_blank" '
        'rel="noopener noreferrer">Download</a>'
        for link in links
    )
    return f"""<li class="usa-collection__item maxw-full custom-list-item">
<div class="usa-collection__body">
<h3 class="usa-collection__heading">{title}</h3>
{anchors}
<ul class="usa-collection__meta" aria-label="More information">
<li class="usa-collection__meta-item">
    <time datetime="{updated}">Last Updated</time>
</li>
<li class="usa-collection__meta-item">
    <time datetime="{next_update}">Next Update</time>
</li></ul></div></li>"""


OUTLOOK = "/media/6460/changes-in-consumer-price-indexes-2024-through-2027.csv?v=58171"
ANNUAL = (
    "/media/6462/annual-percent-changes-in-selected-consumer-price-indexes-"
    "1974-through-2025.csv?v=72576"
)
PRODUCER = "/media/6468/changes-in-producer-price-indexes-2024-through-2027.csv?v=99881"
PRODUCER_ANNUAL = (
    "/media/6470/annual-percent-changes-in-selected-producer-price-indexes-"
    "1974-through-2025.csv?v=51181"
)
FORECASTS = (
    "/media/6464/historical-consumer-price-index-cpi-forecast-series.csv?v=94907"
)
RELEASE = "/media/30472/december-2-2026-release.zip"
OLD_RELEASE = "/media/29517/september-3-2026-release.zip"
SECURITY = "/media/649/data-file-for-interactive-charts.xlsx"

FOOD_PAGE = "<!DOCTYPE html><html><body>" + "".join(
    [
        _item(
            "Changes in Consumer Price Indexes, 2024 through 2027",
            [OUTLOOK.replace("6460", "6459").replace(".csv", ".xlsx"), OUTLOOK],
            "2026-12-23",
            "2027-01-25",
        ),
        _item(
            "Annual percent changes in selected Consumer Price Indexes",
            [ANNUAL],
            "2026-05-22",
            "2027-05-25",
        ),
        _item("Changes in Producer", [PRODUCER], "2026-12-23", "2027-01-25"),
        _item("Annual producer", [PRODUCER_ANNUAL], "2026-05-22", "2027-05-25"),
        _item("Historical CPI forecasts", [FORECASTS], "2026-12-23", "2027-01-25"),
    ]
)
FARM_PAGE = f'<html><a href="{RELEASE}">x</a> <a href="{OLD_RELEASE}">y</a></html>'
SECURITY_PAGE = f'<html><a href="{SECURITY}">Data</a></html>'

NEWEST = "Month-to-month October 2026 to November 2026"
YEAR_OVER_YEAR = "Year-over-year November 2025 to November 2026"
TO_DATE = "Year-to-date avg. 2026 to avg. 2025"
BOUNDS = [
    f"{bound} of forecast interval {year}"
    for year in (2026, 2027)
    for bound in ("Lower bound", "Midpoint", "Upper bound")
]
ATTRIBUTES = [
    "Relative importance",
    NEWEST,
    YEAR_OVER_YEAR,
    TO_DATE,
    "Annual 2024",
    "Annual 2025",
    "20-year historical average",
    *BOUNDS,
]


def _csv(header, rows, start=""):
    lines = [header, *rows]
    text = "\r\n".join(",".join(f'"{cell}"' for cell in line) for line in lines)
    return (start + text + "\r\n").encode()


def _outlook(path, values):
    path = path + [""] * (5 - len(path))
    return [
        [*path, a, "Percent" if a.startswith("Rel") else "Percent change", v]
        for a, v in zip(ATTRIBUTES, values, strict=True)
    ]


HOME = ["All food", "Food at home"]
OUTLOOK_CSV = _csv(
    [
        "Top-level",
        "Aggregate",
        "Mid-level",
        "Low-level",
        "Disaggregate",
        "Attribute",
        "Unit",
        "Value",
    ],
    _outlook(
        ["All food"],
        [
            "100",
            "0.3",
            "3.4",
            "2.8",
            "2.3",
            "2.9",
            "3",
            "2.8",
            "2.9",
            "3",
            "-0.1",
            "2.8",
            "5.8",
        ],
    )
    + _outlook(
        [*HOME, "Sugar and sweets"],
        [
            "2.4",
            "-0.5",
            "4.2",
            "6.2",
            "3",
            "5.1",
            "3.1",
            "6.1",
            "6.3",
            "6.5",
            "-1",
            "3.2",
            "7.7",
        ],
    )
    + _outlook(
        [*HOME, "Eggs"],
        [
            "1.5",
            "-1",
            "-20",
            "-30",
            "8.5",
            "21.9",
            "5",
            "-31",
            "-30",
            "-29",
            "-9",
            "5",
            "20",
        ],
    )
    + _outlook(
        [*HOME, "Cereals and bakery products"],
        [
            "7.5",
            "0.3",
            "2.4",
            "2.4",
            "0.5",
            "1",
            "2.8",
            "2.3",
            "2.4",
            "2.5",
            "-4",
            "0.9",
            "6",
        ],
    )
    + _outlook(
        [*HOME, "Other foods"],
        [
            "12.4",
            "0.7",
            "3.7",
            "2.1",
            "0.6",
            "0.9",
            "2.4",
            "2.1",
            "2.3",
            "2.4",
            "-1.7",
            "3.5",
            "9",
        ],
    ),
)
PRODUCER_CSV = _csv(
    ["Producer Price Index item", "Attribute", "Unit", "Value"],
    [
        ["Unprocessed foodstuffs and feedstuffs", a, "Percent change", v]
        for a, v in zip(
            ATTRIBUTES[1:],
            ["-3.4", "-2", "-1.3", "-3", "4.6", "4", *[""] * 6],
            strict=True,
        )
    ],
)
ANNUAL_CSV = _csv(
    ["Consumer Price Index item", "Year", "Percent change"],
    [
        ["All food", "1974", "14.3"],
        ["All food", "1975", "8.5"],
        ["Other foods", "2022", "12.7"],
        ["Other foods", "2023", "6.6"],
        ["Other foods", "2024", "0.6"],
        ["Other foods", "2025", "0.9"],
    ],
    "\ufeff",
)
PRODUCER_ANNUAL_CSV = _csv(
    ["Producer Price Index item", "Year", "Percent change"],
    [["Unprocessed foodstuffs and feedstuffs", "1974", "5.2"]],
    "\ufeff",
)


def _forecast(
    item,
    month,
    made,
    target,
    *values,
    labels=("Lower bound", "Midpoint", "Upper bound"),
):
    return [
        [item, month, made, target, f"{b} of forecast interval", v]
        for b, v in zip(labels, values, strict=True)
    ]


FORECASTS_CSV = _csv(
    [
        "Consumer Price Index item",
        "Month of forecast",
        "Year of forecast",
        "Year being forecast",
        "Attribute",
        "Forecast percent change",
    ],
    _forecast("All food", "7", "2002", "2003", "-0.2", "1.9", "4.1")
    + _forecast("All food", "8", "2002", "2003", "-0.2", "1.8", "4")
    # ERS labels the three values of this month wrongly.
    + _forecast(
        *("Eggs", "9", "2024", "2025", "-22.2", "4.7", "42.4"),
        labels=("Lower bound", "Lower bound", "Midpoint"),
    )
    + _forecast("Other foods", "9", "2026", "2027", "-3", "1.5", "")
    + _forecast("Other foods", "11", "2026", "2027", "-2.6", "1.8", "6.5")
    + _forecast("Other foods", "12", "2026", "2027", "-1.7", "3.5", "9"),
    "\ufeff",
)

FARM_HEADER = (
    "Year,State,artificialKey,VariableDescriptionTotal,VariableDescriptionPart1,"
    "VariableDescriptionPart2,Amount,unit_desc,PublicationDate,Source,"
    "ChainType_GDP_Deflator"
)
INCOME, DEBT = "FIA{}NTFI--P", "RTA{}SODAEXP"
FARM_ROWS = [
    ("2026", "US", INCOME, "Net farm income", "143577781", "100.000"),
    ("2025", "US", INCOME, "Net farm income", "162767630", "96.621"),
    ("2024", "US", INCOME, "Net farm income", "128059279", "94.137"),
    ("1910", "US", INCOME, "Net farm income", "4176000", ""),
    ("2025", "CA", INCOME, "Net farm income", "25626787", "96.621"),
    ("2024", "CA", INCOME, "Net farm income", "20907680", "94.137"),
    (
        "2026",
        "US",
        "CRA{}AC--VAP",
        "Cash receipts value, all commodities , all",
        "538766866",
        "100.000",
    ),
    (
        "2026",
        "US",
        DEBT,
        "Debt to asset ratio, excl. operator dwellings",
        "13.61",
        "100.000",
    ),
    ("2026", "US", "RTA{}PROP--P", "Operating profit margin ratio", "0.18", "100.000"),
    ("2026", "US", "FBA{}CI--AFP", "Average net cash income, all farms", "55.8", "100"),
]
UNITS = {
    DEBT: "Percent\xa0\xa0\xa0\xa0",
    "RTA{}PROP--P": "Percent\xa0\xa0\xa0\xa0",
    "FBA{}CI--AFP": '"$1,000 per farm"',
}


def farm_zip(rows=FARM_ROWS):
    text = "\r\n".join(
        [FARM_HEADER]
        + [
            f'{year},{state},{key.format(state)},"{title}",a,b,{amount},'
            + UNITS.get(key, '"$1,000\xa0\xa0\xa0\xa0\xa0"')
            + f',"Data as of December 2, 2026.","Source: USDA",{deflator}'
            for year, state, key, title, amount, deflator in rows
        ]
    )
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("December-2-2026-release.csv", text.encode("cp1252"))
    return file.getvalue()


NA = "Not applicable"
SHEETS = {
    "Read me": [["Data download"]],
    "Food security all households": [
        ["Food security in all households"],
        [
            "Year",
            "Category",
            "Subcategory",
            "Sub-subcategory",
            "Total",
            "Food secure-1,000",
            "Food secure-percent",
            "Food insecure-1,000",
            "Food insecure-percent",
            "Low food security-1,000",
            "Low food security-percent",
            "Very low food security-1,000",
            "Very low food security-percent",
        ],
        [2001, "All households", NA, NA]
        + [107824, 96303, 89.3, 11521, 10.7, 8010, 7.4, 3511, 3.3],
        [
            2001,
            "Household composition",
            "With children < 18 years",
            "Married-couple families",
        ]
        + [26182, 23389, 89.3, 2793, 10.7, 2247, 8.6, 546, 2.1],
        [2024, "All households", NA, NA]
        + [133000, 114700, 86.3, 18300, 13.7, 11100, 8.3, 7200, 5.4],
        [2024, "Census geographic region", "South", NA]
        + [52337, 44499, 85, 7838, 15, 4712, 9, 3126, 6],
    ],
    "Child food security trends": [
        ["Child food security trends"],
        [
            "Year",
            "Category",
            "Total",
            "Food-secure households-1,000",
            "Food-secure households-percent",
            "Food-insecure households-1,000",
            "Food-insecure households-percent",
        ],
        [
            2024,
            "Children - by food security status of household",
            "\xa072179",
            "\xa058088",
            80.5,
            "\xa014091",
            19.5,
        ],
        [2024, "Households with Children", 36599, 29860, 81.6, 6739, 18.4],
    ],
    "Food security by State": [
        ["Food security by State"],
        [
            "Year",
            "State",
            "Food insecurity prevalence",
            "Food insecurity\u2013margin of error",
            "Very low food security prevalence",
            "Very low food security\u2013margin of error ",
        ],
        ["2006\u20132008", "U.S. total", 12.2, 0.25, 4.6, 0.18],
        ["2006\u20132008", "CA", 12, 0.74, 4.3, 0.48],
        ["2022\u20132024", "U.S.", 13.341644, 0.396366, 5.207394, 0.212849],
        ["2022\u20132024", "CA", 12.470827, 0.817363, 4.367996, 0.486042],
        ["2022\u20132024", "WA", 10.980025, 1.167941, 3.907864, 0.726873],
    ],
}


def workbook(sheets=SHEETS):
    book = Workbook()
    book.remove(book.active)
    for name, lines in sheets.items():
        sheet = book.create_sheet(name)
        for line in lines:
            sheet.append(line)
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


PAGES = {
    "/data-products/food-price-outlook": FOOD_PAGE.encode(),
    "/data-products/farm-income-and-wealth-statistics/"
    "data-files-us-and-state-level-farm-income-and-wealth-statistics": (
        FARM_PAGE.encode()
    ),
    "/topics/food-nutrition-assistance/food-security-in-the-us/"
    "interactive-charts-and-highlights": SECURITY_PAGE.encode(),
}
FILES = {
    OUTLOOK: OUTLOOK_CSV,
    ANNUAL: ANNUAL_CSV,
    PRODUCER: PRODUCER_CSV,
    PRODUCER_ANNUAL: PRODUCER_ANNUAL_CSV,
    FORECASTS: FORECASTS_CSV,
    RELEASE: farm_zip(),
    SECURITY: workbook(),
}
