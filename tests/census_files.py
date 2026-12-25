"""Small copies of the Census files: the same layout, with a few real rows.

The figures and headings were read in the published files on 2026-12-23. Rows marked
"made up" exist to test a rule that no short real row shows.
"""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()  # noqa: SIM905

# fmt: off
TRADE = [
    ("2025", "0015", "World, Not Seasonally Adjusted", [100.0] * 12, [120.0] * 12),  # made up
    ("2026", "0015", "World, Not Seasonally Adjusted", [100.0] * 10 + [0, 0], [120.0] * 10 + [0, 0]),  # made up
    ("2025", "0004", "World, Seasonally Adjusted", [101.0] * 12, [121.0] * 12),  # made up
    ("2025", "0003", "European Union", [10] * 12, [20] * 12),  # made up
    ("2025", "3310", "Ecuador",
     [832.207627, 748.385015, 597.996037, 576.3632, 752.448178, 669.53833, 845.269892,
      723.326674, 643.434129, 615.178605, 795.629966, 705.786236],
     [818.4762, 757.043043, 912.104888, 852.909089, 777.810542, 709.727307, 855.248188,
      609.115572, 753.737946, 652.718872, 611.339016, 738.624806]),
    ("2026", "3310", "Ecuador",
     [663.841253, 749.484315, 868.254324, 1229.299966, 928.621768, 765.769731,
      922.041678, 1065.207664, 1019.586013, 1227.013517, 0, 0],
     [739.962403, 598.226462, 825.946959, 769.513274, 1064.373739, 1000.171903,
      944.604158, 835.421586, 719.599906, 916.548016, 0, 0]),
    ("2025", "5790", "Korea, North", [0] * 12, [0] * 12),
    ("2025", "5800", "Korea, South", [5] * 12, [6] * 12),  # made up
    ("2011", "7320", "Sudan", [1] * 12, [1] * 12),  # made up
    ("2025", "7321", "Sudan", [2] * 12, [2] * 12),  # made up
]
# fmt: on


def trade_file() -> bytes:
    book = Workbook()
    sheet = book.active
    columns = [*MONTHS, "YR"]
    sheet.append(
        ["year", "CTY_CODE", "CTYNAME"]
        + [f"I{m}" for m in columns]
        + [f"E{m}" for m in columns]
    )
    for year, code, name, exports, imports in TRADE:
        sheet.append([year, code, name, *imports, sum(imports), *exports, sum(exports)])
    return _bytes(book)


def _bytes(book: Workbook) -> bytes:
    file = BytesIO()
    book.save(file)
    return file.getvalue()


def _raised(before: str, mark: str, after: str = "") -> CellRichText:
    parts = [before, TextBlock(InlineFont(vertAlign="superscript"), mark), after]
    return CellRichText([p for p in parts if p])


def report_file() -> bytes:
    """Table 1 of report P60-289, with 5 of its rows."""
    book = Workbook()
    sheet = book.active
    margin = _raised("Margin of error", "2", " (±)")
    sheet["A1"] = "Table with row headers in column A and column headers in rows 4 ..."
    sheet["A2"] = "Table 1.\nIncome Summary Measures by Selected Characteristics"
    sheet["A3"] = "(Income in 2025 dollars, adjusted using the C-CPI-U)"
    sheet["A4"] = "Characteristic"
    sheet["B4"] = _raised("2024", "1")
    sheet["E4"] = 2025
    sheet["H4"] = _raised("Percent change in\nreal median income", "*,3")
    for start in "BE":
        sheet[f"{start}5"] = "Number (thousands)"
    for start in "CF":
        sheet[f"{start}5"] = "Median income\n(dollars)"
    for first, second in ("CD", "FG", "HI"):
        sheet[f"{first}6"] = "Estimate"
        sheet[f"{second}6"] = margin
    spans = "A2:I2 A3:I3 A4:A6 B4:D4 E4:G4 H4:I5 B5:B6 C5:D5 E5:E6 F5:G5 A7:I7 A9:I9"
    for block in spans.split():
        sheet.merge_cells(block)
    change, starred = "##0.0", "\\*##0.0;\\*\\-##0.0"
    rows = [
        ("HOUSEHOLDS",),
        ("All households", 136200, 85210, 1069, 137100, 87460, 1040, 2.6, 1.49),
        ("Type of Household",),
        (
            CellRichText(["...", "Married-couple"]),
            *(63410, 131200, 1745, 64720, 132400, 1841, 0.9, 1.7),
        ),
        (_raised("Residence", "5"),),
        (
            "Inside metropolitan statistical areas",
            *(117800, 89170, 989, 118500, 91450, 849, "N", "N"),
        ),
        (_raised("2024 ", "3"), 1, 2, 3, 4, 5, 6, 7, 8),  # made up
        ("N Not available.",),
        (_raised("", "2", " This number forms the 90 percent confidence interval."),),
        ("Source: U.S. Census Bureau.",),
    ]
    for number, row in enumerate(rows, start=7):
        for column, value in enumerate(row, start=1):
            if sheet.cell(number, column).coordinate not in sheet.merged_cells or (
                column == 1
            ):
                sheet.cell(number, column).value = value
    sheet["H8"].number_format = starred
    sheet["H10"].number_format = change
    return _bytes(book)


GEO_HEADING = "FILEID|STUSAB|SUMLEVEL|COMPONENT|GEO_ID|NAME"
PLACES = [
    "ACSSF|US|010|00|0100000US|United States",
    "ACSSF|US|010|91|0100091US|United States -- Oklahoma Tribal Statistical Area",
    "ACSSF|US|040|00|0400000US06|California",
    "ACSSF|US|040|00|0400000US48|Texas",
    "ACSSF|US|050|00|0500000US06037|Los Angeles County, California",
    "ACSSF|US|050|00|0500000US35013|Doña Ana County, New Mexico",
    "ACSSF|US|160|00|1600000US5361115|Sammamish city, Washington",
]
LINE_HEADING = "Table ID|Line|Indent|Unique ID|Label|Title|Universe|Type"


def _lines_file(year: int) -> str:
    dollars = f"(in {year} inflation-adjusted dollars)"
    income = f"Median Household Income {dollars}|Households|int"
    origin = "Hispanic or Latino Origin by Specific Origin|Total population|int"
    return "\n".join(
        [
            LINE_HEADING,
            "B01002|0.5|0||Median age --|Median Age by Sex|Total population|float",
            "B01002|1.0|1|B01002_001|Total:|Median Age by Sex|Total population|float",
            "B01003|1.0|0|B01003_001|Total|Total Population|Total population|int",
            f"B03001|1.0|0|B03001_001|Total:|{origin}",
            f"B03001|21.0|3|B03001_021|Ecuadorian|{origin}",
            f"B19013|1.0|0|B19013_001|Median household income {dollars}|{income}",
        ]
    )


# The 2025 margins of the United States, Texas (made up) and Sammamish are the three
# kinds a file has: a number, a code, and an open-ended median.
TABLES = {
    (2025, 1, "b19013"): [
        "0100000US|84780|215",
        "0400000US06|100000|500",
        "0400000US48|80000|-222222222",
        "0500000US06037|90000|800",
        "0500000US35013|-666666666|-222222222",
        "1600000US5361115|250001|-333333333",
    ],
    (2024, 1, "b19013"): ["0100000US|81604|128"],
    (2025, 1, "b03001"): ["0100000US|341784859|-555555555|1068919|39874"],
    (2024, 1, "b03001"): ["0100000US|340110990|-555555555|1044023|36540"],
    (2025, 1, "b01003"): ["0100000US|341784859|-555555555"],
    (2024, 5, "b01003"): ["0100000US|1|-555555555"],  # made up
    (2024, 5, "b19013"): [  # made up
        "0100000US|80000|100",
        "0500000US06037|85000|300",
        "0600000US0603790010|1|1",
        "0500000US35013|2|2",  # after the end: must not be read
    ],
}
HEADINGS = {
    "b19013": "GEO_ID|B19013_E001|B19013_M001",
    "b01003": "GEO_ID|B01003_E001|B01003_M001",
    "b03001": "GEO_ID|B03001_E001|B03001_M001|B03001_E021|B03001_M021",
}


def files() -> dict[str, bytes]:
    """Path below the test server -> content."""
    found = {"/country.xlsx": trade_file(), "/report/table1.xlsx": report_file()}
    for (year, n, table), rows in TABLES.items():
        folder = f"/acs/{year}/table-based-SF"
        text = {
            f"{folder}/data/{n}YRData/acsdt{n}y{year}-{table}.dat": "\n".join(
                [HEADINGS[table], *rows]
            ),
            f"{folder}/documentation/Geos{year}{n}YR.txt": "\n".join(
                [GEO_HEADING, *PLACES]
            ),
            f"{folder}/documentation/ACS{year}{n}YR_Table_Shells.txt": _lines_file(
                year
            ),
        }
        found |= {path: body.encode() for path, body in text.items()}
    return found
