"""Tables of the yearly report Income in the United States.

Each table is a spreadsheet laid out for print: headings span several rows and
columns, notes are superscripts, and an asterisk for a significant change exists only
in the cell's number format. This reads all three.
"""

import re
from io import BytesIO
from typing import NamedTuple

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock

from unitedstats.census import constants, files
from unitedstats.census.schemas import ReportRow, ReportTable
from unitedstats.core.errors import InvalidInput, NotFound

MAX_ROWS = 100


class Parsed(NamedTuple):
    title: str
    basis: str
    columns: list[str]
    rows: list[ReportRow]
    notes: list[str]


def _split(value: object) -> tuple[str, list[str]]:
    """The text of a cell without its superscripts, and the superscripts."""
    if value is None:
        return "", []
    parts = value if isinstance(value, CellRichText) else [value]
    text, marks = "", []
    for part in parts:
        if isinstance(part, TextBlock) and part.font.vertAlign == "superscript":
            marks += [m for m in re.split(r"[,\s]+", part.text) if m]
        else:
            text += str(part)
    return " ".join(text.split()), marks


def parse(content: bytes) -> Parsed:
    sheet = load_workbook(BytesIO(content), rich_text=True).worksheets[0]
    # A spanning heading keeps its text in the first cell only: copy it to the rest.
    spans = {}
    header_end = 0
    for block in sheet.merged_cells.ranges:
        if block.min_row == 4 and block.min_col == 1:
            header_end = block.max_row
        for row in range(block.min_row, block.max_row + 1):
            for column in range(block.min_col, block.max_col + 1):
                spans[row, column] = (block.min_row, block.min_col)
    if not header_end:
        raise ValueError("no heading in cell A4")

    columns: dict[int, str] = {}
    for column in range(2, sheet.max_column + 1):
        parts = []
        for row in range(4, header_end + 1):
            at = spans.get((row, column), (row, column))
            text = _split(sheet.cell(*at).value)[0]
            if text and text not in parts:
                parts.append(text)
        if parts:
            columns[column] = " | ".join(parts)

    body = list(sheet.iter_rows(min_row=header_end + 1))
    last = max(i for i, row in enumerate(body) if isinstance(row[1].value, int | float))
    rows = []
    section = None
    for cells in body[: last + 1]:
        label, marks = _split(cells[0].value)
        if not label:
            continue
        if all(cell.value is None for cell in cells[1:]):
            section = label
            continue
        values: list[float | None] = []
        significant = []
        for column, heading in columns.items():
            cell = cells[column - 1]
            # "N", for not available, is the only text among the values.
            value = cell.value if isinstance(cell.value, int | float) else None
            values.append(value)
            if value is not None and cell.number_format.startswith("\\*"):
                significant.append(heading)
        rows.append(
            ReportRow(
                section=section,
                label=label.lstrip(". "),
                values=values,
                significant=significant,
                footnotes=marks,
            )
        )
    notes = []
    for cells in body[last + 1 :]:
        text, marks = _split(cells[0].value)
        if text:
            notes.append(" ".join([*marks, text]))
    return Parsed(
        _split(sheet["A2"].value)[0],
        _split(sheet["A3"].value)[0].strip("()"),
        list(columns.values()),
        rows,
        notes,
    )


async def get_report_table(table: int, row_contains: str | None) -> ReportTable:
    if not 1 <= table <= constants.REPORT_TABLES:
        raise InvalidInput(f"The report has tables 1 to {constants.REPORT_TABLES}.")
    loaded = await files.load(f"{constants.REPORT_FILES}/table{table}.xlsx", parse)
    parsed = loaded.value
    rows = parsed.rows
    if row_contains:
        wanted = row_contains.strip().lower()
        rows = [
            r for r in rows if wanted in r.label.lower() or wanted == _lower(r.section)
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
    return ReportTable(
        table=table,
        title=parsed.title,
        basis=parsed.basis,
        columns=parsed.columns,
        rows=rows[:MAX_ROWS],
        total_rows=len(rows),
        notes=parsed.notes,
        warnings=warnings,
        citation=(
            f"U.S. Census Bureau, Income in the United States: "
            f"{constants.REPORT_YEAR}, Report {constants.REPORT_NUMBER}, Table "
            f"{table}, {constants.REPORT_PAGE}, "
            f"retrieved {loaded.retrieved_at:%Y-%m-%d}."
        ),
        provenance=loaded.provenance("census-income-report"),
    )


def _lower(text: str | None) -> str:
    return (text or "").lower()
