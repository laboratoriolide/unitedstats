"""Small copies of the poverty and health insurance tables, with a few real rows.

The layout was read in the published files on 2026-12-25: where the title and the
headings are, which cells are merged, and how Census writes signs and missing values.
"""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

HIDDEN = "Table with row headers in column A and column headers in rows 4 to 6."
SOURCE = "Source: U.S. Census Bureau, Current Population Survey."
STARRED = {"H9": "\\*0.0;\\*\\-0.0"}


def raised(before: str, mark: str, after: str = "") -> CellRichText:
    parts = [before, TextBlock(InlineFont(vertAlign="superscript"), mark), after]
    return CellRichText([p for p in parts if p])


MARGIN = raised("Margin of error", "2", " (±)")


def _book(rows, merged="", formats=None, column=1) -> bytes:
    book = Workbook()
    sheet = book.active
    for number, row in enumerate(rows, start=1):
        for at, value in enumerate(row, start=column):
            if value is not None:
                sheet.cell(number, at).value = value
    for block in merged.split():
        sheet.merge_cells(block)
    for cell, form in (formats or {}).items():
        sheet[cell].number_format = form
    file = BytesIO()
    book.save(file)
    return file.getvalue()


def official() -> bytes:
    """Poverty table 1, without the columns on everyone."""
    rows = [
        (HIDDEN,),
        ("Table 1.\nNumber and Percentage of People in Poverty",),
        ("(Population in thousands. Margin of error in thousands or percent.)",),
        ("Characteristic", raised("2024", "1"), None, None, 2025, None, None, "Change"),
        (None, "Below poverty", None, None, "Below poverty"),
        (None, "Number", "Percent", MARGIN, "Number", "Percent", MARGIN, "Percent"),
        ("PEOPLE",),
        (),
        ("....Total", 36030, 10.7, 0.3, 34510, 10.2, 0.3, -0.5),
        ("Age",),
        ("Under 18 years", 10370, 14.4, 0.6, 9607, 13.4, 0.6, "Z"),
        ("N Not available. Z Rounds to zero.",),
        (SOURCE,),
    ]
    merged = "A2:H2 A3:H3 A4:A6 B4:D4 E4:G4 B5:D5 E5:G5 H4:H5 A7:H7"
    return _book(rows, merged, STARRED)


def history() -> bytes:
    """Poverty table 12: the table's own first heading stands over the columns."""
    rows = [
        (6,),
        ("Table 12. \nPoverty Status of People",),
        ("(Population in thousands.)",),
        ("All Races",),
        ("Year", "All people"),
        (None, "Number", "Percent"),
        (2025, 34510, 10.2),
        ("2024 (2)", 36030, 10.7),
        ("2017 (3)", 39560, 12.3),  # the first row of a year has the new method
        (2017, 39700, 12.3),
        ("White Alone",),
        ("Year", "All people"),
        (None, "Number", "Percent"),
        (2025, 21960, 9.0),
        ("2024 (2)", "N", 9.3),
        (SOURCE,),
    ]
    merged = "A2:C2 A3:C3 A4:C4 A5:A6 B5:C5 A12:A13 B12:C12"
    return _book(rows, merged)


def ratios() -> bytes:
    """Poverty table 16: years and measures on rows of their own."""
    both = raised("....Official", "+")
    rows = [
        (HIDDEN,),
        ("Table 16.\nPercentage of People by Ratio of Income to Threshold",),
        ("(Margin of error in percentage points.)",),
        ("Characteristic", "Less than 0.50", MARGIN),
        ("............................2025",),
        (both,),
        ("............All people", 4.9, 0.2),
        ("Age",),
        ("Under 18 years", 6.1, 0.4),
        ("....SPM",),
        ("............All people", 4.7, 0.2),  # made up
        ("............................2024",),
        (both,),
        ("............All people", 5.0, 0.2),  # made up
        (SOURCE,),
    ]
    return _book(rows, "A2:C2 A3:C3 A5:C5 A6:C6")


def states() -> bytes:
    """Poverty table 17, with the signs of table 15 in a last column."""
    plus = raised("Official", "+")
    rows = [
        (HIDDEN,),
        ("Table 17.\nPeople in Poverty by State Using 3-Year Average: 2023 to 2025",),
        ("(Numbers in thousands. Margin of error in percentage points.)",),
        ("State", plus, None, "SPM", None, "Louisiana"),
        (None, "Percent", MARGIN, "Percent", MARGIN),
        ("....United States", 10.7, 0.2, 13.0, 0.2),
        ("Alabama", 15.2, 1.6, 14.4, 1.4, "+"),
        (SOURCE,),
    ]
    return _book(rows, "A2:F2 A3:F3 A4:A5 B4:C4 D4:E4")


def coverage() -> bytes:
    """Insurance table 1: starts in column B, with numbers written as text."""
    rows = [
        (HIDDEN,),
        ("Table 1. ",),
        ("Number of People by Health Insurance Coverage Status and Type",),
        (),
        ("(Numbers in thousands. Margins of error in thousands.)",),
        (),
        (),
        (
            "Coverage type",
            raised("2024", "1"),
            None,
            2025,
            None,
            "Year\u2011to\u2011year",
        ),
        (),
        (None, "Number", MARGIN, "Number", MARGIN),
        ("     Total", 336800, 153, 337900, 139, "*1,108"),
        ("Medicaid", 59220, 1042, 57800, 1063, "*-1,418"),
        ("Uninsured", 26940, 622, 26670, 764, -268),
        (),
        (SOURCE,),
    ]
    return _book(rows, "B3:F3 B5:F6 B8:B10 C8:D9 E8:F9 G8:G10", column=2)


def panels() -> bytes:
    """Insurance table 5: two tables, one above the other."""
    top = ("Characteristic", raised("2024", "1"), None, 2025, None)
    under = (None, "Percent", MARGIN, "Percent", MARGIN)
    rows = [
        (HIDDEN,),
        ("Table 5. Percentage of People Without Health Insurance Coverage",),
        ("Information on confidentiality protection is available elsewhere.",),
        ("Under 19 Years",),
        top,
        under,
        ("....Total, Under 19 years", 6.1, 0.3, 5.8, 0.4),
        ("Region",),
        ("South", 8.0, 0.6, 7.9, 0.7),  # made up
        ("19 to 64 Years",),
        top,
        under,
        ("....Total, 19 to 64 years", 11.1, 0.3, 11.0, 0.3),  # 2024 made up
        ("Region",),
        ("South", 15.0, 0.6, 15.1, 0.7),  # made up
        (SOURCE,),
    ]
    merged = "A2:E2 A3:E3 A4:E4 A5:A6 B5:C5 D5:E5 A8:E8 A11:A12 B11:C11 D11:E11"
    return _book(rows, merged)


def rates() -> bytes:
    """Insurance table 6: the oldest year first, with the label on the last row."""
    rows = [
        (),
        ("Table 6. Uninsured Rate: 2013 to 2025",),
        ("Information on confidentiality protection is available elsewhere.",),
        ("(Margins of error in percentage points.)",),
        ("All Persons",),
        (None, "All persons", None, "Under 19 years", None),
        ("Year", *[raised("Uninsured", "1", " Percent"), MARGIN] * 2),
        (2013, 13.3, 0.2, 7.5, 0.3),
        (raised("2017", "4"), 8.8, 0.2, 5.4, 0.3),  # made up
        (raised("2017", "5"), 7.9, 0.2, 5.0, 0.3),  # made up
        (2025, 7.9, 0.2, 5.8, 0.4),
        (SOURCE,),
    ]
    return _book(rows, "A2:C2 A3:E3 A4:E4 A5:E5 B6:C6 D6:E6")


def expansion() -> bytes:
    """Insurance table 7: the same labels under children and under adults."""
    rows = [
        (HIDDEN,),
        ("Table 7. Percentage of People Without Health Insurance Coverage",),
        ("Characteristic", raised("2024", "1"), None),
        (None, "Percent", MARGIN),
        (raised("Under 19 years", "4"), 6.1, 0.3),
        ("..Below 100 percent of poverty", 10.3, 1.5),
        ("..At or above 400 percent of poverty", 2.7, 0.4),
        ("19 to 64 years", 11.1, 0.3),  # made up
        ("..Below 100 percent of poverty", 23.7, 1.3),
        ("..At or above 400 percent of poverty", 4.0, 0.3),  # made up
        (SOURCE,),
    ]
    return _book(rows, "A2:C2 A3:A4 B3:C3")


def distribution() -> bytes:
    """Income table 5: two kinds of income, each with the same headings and rows."""
    share = ("Share of Aggregate Income by Percentile (Percent)",)
    rows = [
        (HIDDEN,),
        ("Table 5.\nIncome Distribution Measures",),
        ("(Income in 2025 dollars.)",),
        ("Measure", raised("2024", "1"), None, 2025, None),
        (None, "Estimate", MARGIN, "Estimate", MARGIN),
        ("MONEY INCOME",),
        share,
        ("Lowest quintile", 3.0, 0.06, 3.0, 0.06),
        ("Summary Measures",),
        ("Gini index of income inequality", 0.489, 0.0037, 0.49, 0.0036),
        ("EQUIVALENCE-ADJUSTED INCOME",),
        share,
        ("Lowest quintile", 3.5, 0.06, 3.5, 0.06),
        ("Summary Measures",),
        ("Gini index of income inequality", 0.466, 0.0037, 0.468, 0.0036),
        (SOURCE,),
    ]
    return _book(rows, "A2:E2 A3:E3 A4:A5 B4:C4 D4:E4")


def households() -> bytes:
    """Income table 1: a woman alone and a family she heads have almost one name."""
    rows = [
        (HIDDEN,),
        ("Table 1.\nIncome Summary Measures",),
        ("(Income in 2025 dollars.)",),
        ("Characteristic", "Median income (dollars)"),
        ("HOUSEHOLDS",),
        ("All households", 87460),
        ("Type of Household",),
        ("Family households", 112800),  # made up
        ("...Female householder, no spouse present", 63530),
        ("Nonfamily households", 52000),  # made up
        ("...Female householder", 45430),
        ("Region",),
        ("Northeast", 95000),  # made up
        (SOURCE,),
    ]
    return _book(rows, "A2:B2 A3:B3")


def earnings() -> bytes:
    """Income table 11: two groups of workers, with a figure right under each."""
    rows = [
        (HIDDEN,),
        ("Table 11.\nEarnings Summary Measures",),
        ("(Earnings in 2025 dollars.)",),
        ("Characteristic", "Median earnings (dollars)"),
        ("PEOPLE WITH EARNINGS",),
        ("Total", 53000),  # the figures of this table are made up
        ("Sex",),
        ("Male", 60000),
        ("FULL-TIME, YEAR-ROUND WORKERS",),
        ("Total", 65000),
        ("Sex",),
        ("Male", 71000),
        (SOURCE,),
    ]
    return _book(rows, "A2:B2 A3:B3")


def by_year() -> bytes:
    """Insurance table 3: a year is given only in the label of its first row."""
    rows = [
        (HIDDEN,),
        ("Table 3. ",),
        ("Percentage of People by Health Insurance Coverage",),
        ("(Numbers in thousands.)",),
        ("Characteristic", "Uninsured"),
        (None, "Percent", MARGIN),
        (" 2025 Total", 7.9, 0.2),
        ("Region",),
        ("South", 11.0, 0.4),  # made up
        (" 2024 Total", 8.0, 0.2),
        ("Region",),
        ("South", 11.3, 0.4),  # made up
        (SOURCE,),
    ]
    return _book(rows, "B3:D3 B4:D4 B5:B6 C5:D5", column=2)


def files() -> dict[str, bytes]:
    return {
        "/income/table1.xlsx": households(),
        "/income/table5.xlsx": distribution(),
        "/income/table11.xlsx": earnings(),
        "/poverty/table_1_opm_person.xlsx": official(),
        "/poverty/table_12_hstpov2.xlsx": history(),
        "/poverty/table_16_spm_opm_plus_income_pov_ratios.xlsx": ratios(),
        "/poverty/table_17_spm_opm_state.xlsx": states(),
        "/insurance/table1.xlsx": coverage(),
        "/insurance/table3.xlsx": by_year(),
        "/insurance/table5.xlsx": panels(),
        "/insurance/table6.xlsx": rates(),
        "/insurance/table7.xlsx": expansion(),
    }
