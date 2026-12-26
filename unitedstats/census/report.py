"""Tables of the yearly reports on income, poverty and health insurance.

Each table is a spreadsheet laid out for print: headings span several rows and
columns, notes are superscripts, and an asterisk for a significant change often exists
only in the cell's number format. Some tables repeat their headings halfway down, or
hold several smaller tables. This reads all of that.
"""

import re
from collections import Counter
from collections.abc import Iterator
from io import BytesIO
from typing import NamedTuple

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.worksheet.worksheet import Worksheet

from unitedstats.census import constants, files
from unitedstats.census.schemas import Report, ReportRow, ReportTable
from unitedstats.core.errors import InvalidInput, NotFound

MAX_ROWS = 100

# How Census writes what is not a number. Z rounds to zero; the rest have no value.
ZERO = "Z"
NO_VALUE = {"N", "(N)", "NA", "(NA)", "B", "(B)", "X", "(X)", "S", "(S)", "D", "-"}
SIGNS = {"+", "-"}  # table 15 of the poverty report compares the states with these
NUMBER = re.compile(r"(\*?)([-+]?[\d,]*\.?\d+)")
YEAR = re.compile(r"(?:19|20)\d\d")
BOILERPLATE = ("Table with row headers", "Information on confidentiality")
# Headings that divide what is under them, from the widest to the narrowest. Census
# puts them on rows of their own, one after the other.
LEVELS = (
    YEAR,
    re.compile(r"official\+?|spm", re.IGNORECASE),
    None,  # a heading right above another one, such as "MONEY INCOME"
    None,  # any other heading, such as "Age"
    re.compile(r"number|percent", re.IGNORECASE),
)
OUTER, ANY = 2, 3


class Published(NamedTuple):
    """One of the yearly reports."""

    title: str
    number: str
    page: str
    files: tuple[str, ...]  # one address for each table, in order
    source: str


class Parsed(NamedTuple):
    title: str
    basis: str
    columns: list[str]
    rows: list[ReportRow]
    notes: list[str]
    left_out: int = 0  # columns that hold signs, not numbers


def published(report: Report) -> Published:
    if report == "poverty":
        return Published(
            "Poverty in the United States",
            constants.POVERTY_NUMBER,
            constants.POVERTY_PAGE,
            tuple(
                f"{constants.POVERTY_FILES}/{name}.xlsx"
                for name in constants.POVERTY_TABLES
            ),
            "census-poverty-report",
        )
    if report == "health_insurance":
        return Published(
            "Health Insurance Coverage in the United States",
            constants.INSURANCE_NUMBER,
            constants.INSURANCE_PAGE,
            tuple(
                f"{constants.INSURANCE_FILES}/table{n}.xlsx"
                for n in range(1, constants.INSURANCE_TABLES + 1)
            ),
            "census-health-insurance-report",
        )
    return Published(
        "Income in the United States",
        constants.REPORT_NUMBER,
        constants.REPORT_PAGE,
        tuple(
            f"{constants.REPORT_FILES}/table{n}.xlsx"
            for n in range(1, constants.REPORT_TABLES + 1)
        ),
        "census-income-report",
    )


# What each table of the poverty report measures.
OFFICIAL = {1, 2, 3, 10, 12, 13, 14, 15}
SUPPLEMENTAL = {4, 5, 6, 8}
OFFICIAL_PLUS = {9}
MEASURES = {
    "official": (
        "Official poverty measure, the one behind the official poverty rate: cash "
        "income before taxes against a threshold based on the cost of food in 1963."
    ),
    "supplemental": (
        "Supplemental Poverty Measure (SPM), not the official rate: it adds noncash "
        "benefits and tax credits, subtracts taxes, work and medical expenses, and "
        "adjusts for housing costs."
    ),
    "official+": (
        "Official+: the official measure counted over the people the SPM covers, so "
        "that the two can be compared. The official rate itself is in table 1."
    ),
    "both": (
        "Two measures side by side: the columns or sections named Official or "
        "Official+ and those named SPM (Supplemental Poverty Measure). They are not "
        "the same rate. The official rate itself is in table 1."
    ),
    "insurance": (
        "From the Current Population Survey. Uninsured means without coverage for the "
        "whole calendar year. The ACS asks about coverage on the day of the interview, "
        "so its rate is another measure."
    ),
}


def measure(report: Report, table: int, name: str = "") -> str | None:
    """What a table measures, or one of its columns or rows if `name` has a measure."""
    if report == "income":
        return None
    if report == "health_insurance":
        return MEASURES["insurance"]
    if table in OFFICIAL:
        return MEASURES["official"]
    if table in SUPPLEMENTAL:
        return MEASURES["supplemental"]
    if table in OFFICIAL_PLUS or "official+" in name.lower():
        return MEASURES["official+"]
    if re.search(r"\bspm\b|supplemental|owners|renters", name, re.IGNORECASE):
        return MEASURES["supplemental"]
    if "official" in name.lower():
        return MEASURES["official"]
    return MEASURES["both"]


def _split(value: object) -> tuple[str, list[str]]:
    """The text of a cell without its superscripts, and the superscripts."""
    if value is None:
        return "", []
    parts = value if isinstance(value, CellRichText) else [value]
    text, marks = "", []
    for part in parts:
        # "Official+" is the name of a measure, not a note.
        if (
            isinstance(part, TextBlock)
            and part.font.vertAlign == "superscript"
            and part.text.strip() != "+"
        ):
            marks += [m for m in re.split(r"[,\s]+", part.text) if m]
        else:
            text += str(part)
    text = text.replace("\N{NON-BREAKING HYPHEN}", "-")
    return " ".join(text.split()), marks


def _value(cell: object, number_format: str) -> tuple[float | None, bool]:
    """The number in a cell, and whether Census marks it as significant."""
    if isinstance(cell, bool) or cell is None:
        return None, False
    if isinstance(cell, int | float):
        # A format with no digits prints letters such as (NA) in place of the number.
        if not re.search(r"[0#]|General|@", number_format):
            return None, False
        return cell, number_format.startswith("\\*")
    text = _split(cell)[0].replace("\N{MINUS SIGN}", "-").replace("\N{EN DASH}", "-")
    if text == ZERO:
        return 0.0, False
    if match := NUMBER.fullmatch(text):
        number = float(match[2].replace(",", ""))
        return number, bool(match[1])
    if text and text not in NO_VALUE | SIGNS:
        raise ValueError(f"{text[:40]!r} among the figures")
    return None, False


def _is_number(cell: object) -> bool:
    if isinstance(cell, int | float):
        return True
    return isinstance(cell, str) and bool(NUMBER.fullmatch(cell.strip()))


class _Sheet:
    """A sheet whose merged cells all give the text of the first one."""

    def __init__(self, sheet: Worksheet) -> None:
        self.sheet = sheet
        self.first = sheet.min_column
        # What stands over the labels, such as "Characteristic". Set with the heading.
        self.titles: set[str] = set()
        self.spans = {
            (row, column): block
            for block in sheet.merged_cells.ranges
            for row in range(block.min_row, block.max_row + 1)
            for column in range(block.min_col, block.max_col + 1)
        }

    def label(self, row: int) -> tuple[str, list[str]]:
        text, marks = _split(self.sheet.cell(row, self.first).value)
        # Some years carry their note as text: "2024 (2)".
        if match := re.fullmatch(rf"({YEAR.pattern}) \(?(\d+)\)?", text):
            return match[1], [*marks, match[2]]
        return text, marks

    def indent(self, row: int) -> int:
        """The dots or spaces before a label."""
        value = self.sheet.cell(row, self.first).value
        text = str(value) if value is not None else ""
        return len(text) - len(text.lstrip(". "))

    def text(self, row: int, column: int) -> str:
        block = self.spans.get((row, column))
        at = (block.min_row, block.min_col) if block else (row, column)
        return _split(self.sheet.cell(*at).value)[0]

    def beyond_label(self, row: int) -> list[object]:
        cells = self.sheet[row]
        return [c.value for c in cells[(self.first - (cells[0].column or 1)) + 1 :]]

    def label_only(self, row: int) -> bool:
        return all(value is None for value in self.beyond_label(row))

    def heading(self) -> tuple[int, int]:
        """First and last row of the column headings."""
        start = next(
            (
                row
                for row in range(1, self.sheet.max_row + 1)
                if not self.label_only(row)
            ),
            None,
        )
        if start is None:
            raise ValueError("no column headings")
        end = start
        while not self.label(end)[0]:  # the label can be on the last row only
            end += 1
            if end > start + 5:
                raise ValueError("no heading over the labels")
        self.titles = {self.label(end)[0]}
        block = self.spans.get((end, self.first))
        return start, max(end, block.max_row if block else end)


def _columns(sheet: _Sheet, start: int, end: int) -> dict[int, str]:
    columns = {}
    for column in range(sheet.first + 1, sheet.sheet.max_column + 1):
        parts: list[str] = []
        for row in range(start, end + 1):
            text = sheet.text(row, column)
            if text and text not in parts:
                parts.append(text)
        if parts:
            columns[column] = " | ".join(parts)
    return columns


def _level(heading: str) -> int:
    forms = enumerate(LEVELS)
    return next((i for i, form in forms if form and form.fullmatch(heading)), ANY)


def _section(levels: list[str | None]) -> str | None:
    return " > ".join(text for text in levels if text) or None


def _with_parents(rows: list[ReportRow], indents: list[int]) -> list[ReportRow]:
    """Put each indented row under the rows it is part of.

    "Female householder" of the income report is a woman living without family, because
    it is printed under "Nonfamily households".
    """
    result: list[ReportRow] = []
    above: list[tuple[int, str]] = []  # indent and label of the rows it can be part of
    for i, (row, indent) in enumerate(zip(rows, indents, strict=True)):
        if i and row.section != rows[i - 1].section:
            above = []
        if not YEAR.fullmatch(row.label):
            above = [(at, label) for at, label in above if at < indent]
            parents = [label for _, label in above]
            above.append((indent, row.label))
            row = row.model_copy(update={"section": _section([row.section, *parents])})
        result.append(row)
    return _told_apart(result, indents)


def _told_apart(rows: list[ReportRow], indents: list[int]) -> list[ReportRow]:
    """Tell apart rows that still share a name, by the row each one is printed under.

    "Below 100 percent of poverty" comes once under children and once under adults.
    """
    names = Counter((row.section, row.label) for row in rows)
    result = []
    for i, row in enumerate(rows):
        if names[row.section, row.label] > 1 and not YEAR.fullmatch(row.label):
            above = [
                (rows[j].label, indents[j])
                for j in range(i - 1, -1, -1)
                if rows[j].section == row.section
                and names[rows[j].section, rows[j].label] == 1
            ]
            closer = [label for label, indent in above if indent < indents[i]]
            parent = next(iter(closer or [label for label, _ in above]), None)
            row = row.model_copy(update={"section": _section([row.section, parent])})
        result.append(row)
    return result


def _is_heading(sheet: _Sheet, row: int, known: set[str]) -> bool:
    """Whether a row below the headings repeats them."""
    if sheet.label(row)[0] in sheet.titles:
        return True
    texts = [
        text
        for value in sheet.beyond_label(row)
        if isinstance(value, str | CellRichText) and (text := _split(value)[0])
    ]
    return any(text in known for text in texts)


def _body(
    sheet: _Sheet, rows: range, columns: dict[int, str], known: set[str], panel: str
) -> Iterator[tuple[ReportRow, int]]:
    """Each row, and how far its label is indented."""
    years = sum(YEAR.fullmatch(sheet.label(row)[0]) is not None for row in rows)
    by_year = years > len(rows) / 3

    def name_of(row: int) -> str:
        return sheet.label(row)[0].lstrip(". ")

    capitals = {name_of(row) for row in rows if sheet.label_only(row)}
    capitals = {name for name in capitals if name.isupper()}
    parts = capitals if len(capitals) > 1 else set()
    levels: list[str | None] = [None] * len(LEVELS)
    if by_year:
        # One small table for each group of people, with a row for each year.
        levels[ANY], panel = panel or None, ""
    for row in rows:
        if _is_heading(sheet, row, known):
            continue
        label, marks = sheet.label(row)
        indent = sheet.indent(row)
        label = label.lstrip(". ")
        if not label:
            continue
        if sheet.label_only(row):
            after = next((r for r in range(row + 1, rows.stop) if sheet.label(r)[0]), 0)
            if not by_year and after and _is_heading(sheet, after, known):
                panel, levels = label, [None] * len(LEVELS)
                continue
            level = _level(label)
            # "MONEY INCOME" is over other headings: they follow it at once, or it is in
            # capitals and another such heading starts a second part.
            above = after and sheet.label_only(after) and _level(name_of(after)) == ANY
            if level == ANY and not by_year and (above or label in parts):
                level = OUTER
            levels[level:] = [label, *[None] * (len(LEVELS) - level - 1)]
            continue
        if total := re.fullmatch(rf"({YEAR.pattern}) (Total)", label):
            # One table starts each year this way, with no heading for the year.
            levels, label = [total[1], *[None] * (len(LEVELS) - 1)], total[2]
        values: list[float | None] = []
        significant = []
        for column, heading in columns.items():
            cell = sheet.sheet.cell(row, column)
            value, marked = _value(cell.value, cell.number_format)
            values.append(value)
            if marked:
                significant.append(heading)
        printed = ReportRow(
            section=_section([panel, *levels]),
            label=label,
            values=values,
            significant=significant,
            footnotes=marks,
        )
        yield printed, indent


def parse(content: bytes) -> Parsed:
    sheet = _Sheet(load_workbook(BytesIO(content), rich_text=True).worksheets[0])
    start, end = sheet.heading()
    above = [text for row in range(1, start) if (text := sheet.label(row)[0])]
    above = [text for text in above if not text.startswith(BOILERPLATE)]
    # The hidden first row of one table holds only a digit.
    while above and not above[0].startswith("Table "):
        above.pop(0)
    if not above:
        raise ValueError("no title")
    if re.fullmatch(r"Table \d+\.", above[0]) and len(above) > 1:
        above[:2] = [" ".join(above[:2])]
    title, *rest = above
    basis = " ".join(text.strip("()") for text in rest if text.startswith("("))
    # A heading over the whole table names its first part.
    panel = next((text for text in rest if not text.startswith("(")), "")

    columns = _columns(sheet, start, end)
    if not columns:
        raise ValueError("no column headings")
    known = {
        text
        for row in range(start, end + 1)
        for column in columns
        if (text := sheet.text(row, column))
    }
    last = max(
        row
        for row in range(end + 1, sheet.sheet.max_row + 1)
        if sheet.label(row)[0] and any(map(_is_number, sheet.beyond_label(row)))
    )
    body = list(_body(sheet, range(end + 1, last + 1), columns, known, panel))
    rows = _with_parents([row for row, _ in body], [indent for _, indent in body])

    filled = [
        i for i in range(len(columns)) if any(r.values[i] is not None for r in rows)
    ]
    names = list(columns.values())
    if len(filled) < len(names):
        rows = [
            r.model_copy(update={"values": [r.values[i] for i in filled]}) for r in rows
        ]
    notes = []
    for row in range(last + 1, sheet.sheet.max_row + 1):
        text, marks = sheet.label(row)
        if text:
            notes.append(" ".join([*marks, text]))
    return Parsed(
        title,
        basis,
        [names[i] for i in filled],
        rows,
        notes,
        len(names) - len(filled),
    )


async def read_table(report: Report, table: int) -> files.Loaded[Parsed]:
    """A whole table, however long."""
    tables = published(report).files
    if not 1 <= table <= len(tables):
        raise InvalidInput(
            f"The {report.replace('_', ' ')} report has tables 1 to {len(tables)}."
        )
    return await files.load(tables[table - 1], parse)


def _in_section(wanted: str, section: str | None) -> bool:
    path = (section or "").lower()
    return wanted == path or wanted in path.split(" > ")


async def get_report_table(
    table: int, row_contains: str | None, report: Report = "income"
) -> ReportTable:
    loaded = await read_table(report, table)
    parsed = loaded.value
    rows = parsed.rows
    if row_contains:
        wanted = row_contains.strip().lower()
        rows = [
            r
            for r in rows
            if wanted in r.label.lower() or _in_section(wanted, r.section)
        ]
        if not rows:
            sections = dict.fromkeys(r.section for r in parsed.rows if r.section)
            raise NotFound(
                f"No row of table {table} matches {row_contains!r}. Sections: "
                f"{'; '.join(sections) or 'none'}. Some rows: "
                f"{'; '.join(r.label for r in parsed.rows[:15])}."
            )
    warnings = []
    if len(rows) > MAX_ROWS:
        warnings.append(
            f"The first {MAX_ROWS} of {len(rows)} rows. Use row_contains with a "
            "section or a label to get the others."
        )
    if parsed.left_out:
        warnings.append(
            f"Columns left out because they hold no numbers: {parsed.left_out}. The "
            "Excel file has them."
        )
    about = published(report)
    return ReportTable(
        report=report,
        table=table,
        title=parsed.title,
        measure=measure(report, table),
        basis=parsed.basis,
        columns=parsed.columns,
        rows=rows[:MAX_ROWS],
        total_rows=len(rows),
        notes=parsed.notes,
        warnings=warnings,
        citation=(
            f"U.S. Census Bureau, {about.title}: "
            f"{constants.REPORT_YEAR}, Report {about.number}, Table "
            f"{table}, {about.page}, "
            f"retrieved {loaded.retrieved_at:%Y-%m-%d}."
        ),
        provenance=loaded.provenance(about.source),
    )
