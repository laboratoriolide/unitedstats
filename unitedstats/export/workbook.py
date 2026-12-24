"""Turns the result of any data tool into an Excel workbook.

Each list in the result becomes a sheet with one row per figure. The Source sheet keeps
what a reader needs to cite the figures: units, citations, warnings and notices.
"""

import json
import re
from collections.abc import Iterable, Iterator
from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell, WriteOnlyCell
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

Row = dict[str, Any]
SOURCE = "Source"
MAX_WIDTH = 60
# Rows looked at to choose the width of a column.
WIDTH_SAMPLE = 200


def _records(value: Any) -> bool:
    return isinstance(value, list) and any(isinstance(item, dict) for item in value)


def _flatten(item: Row, columns: list[str]) -> Iterator[Row]:
    """The rows of one record: one, or one for each record in a list inside it."""
    row: Row = {}
    inside: list[tuple[str, list[Row]]] = []
    for key, value in item.items():
        if key == "citation":
            continue  # On the Source sheet, rather than on every row.
        if key == "values" and isinstance(value, list) and len(value) == len(columns):
            row |= dict(zip(columns, value, strict=True))
        elif isinstance(value, dict):
            row |= {f"{key}_{name}": part for name, part in value.items()}
        elif _records(value):
            inside.append((key, value))
        elif isinstance(value, list):
            if not value:
                continue
            row[key] = "; ".join(map(str, value))
        else:
            row[key] = value
    if not inside:
        yield row
    for key, records in inside:
        for record in records:
            for inner in _flatten(record, columns):
                yield row | {
                    (f"{key}_{name}" if name in row else name): value
                    for name, value in inner.items()
                }


def tables(data: Row) -> dict[str, list[Row]]:
    """Sheet name -> rows."""
    columns = data.get("columns")
    columns = columns if isinstance(columns, list) else []
    found = {}
    for key, value in data.items():
        if key == "provenance":
            continue
        records = [value] if isinstance(value, dict) else value
        if _records(records):
            found[key] = [row for item in records for row in _flatten(item, columns)]
    return found


def _citations(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, part in value.items():
            if key == "citation" and part:
                yield part
            elif key == "citations":
                yield from part
            else:
                yield from _citations(part)
    elif isinstance(value, list):
        for part in value:
            yield from _citations(part)


def citations(data: Row) -> list[str]:
    return list(dict.fromkeys(_citations(data)))


def _about(data: Row, tool_name: str, arguments: Row) -> Iterator[tuple[str, Any]]:
    for key, value in data.items():
        if key in ("provenance", "citation", "citations") or isinstance(value, dict):
            continue
        if isinstance(value, list):
            if not _records(value):
                yield from ((key, part) for part in value)
        elif value is not None:
            yield key, value
    yield from (("citation", text) for text in citations(data))
    provenance = data["provenance"]
    for origin in provenance if isinstance(provenance, list) else [provenance]:
        yield from ((key, value) for key, value in origin.items() if value is not None)
    yield "tool", tool_name
    yield "arguments", json.dumps(arguments, ensure_ascii=False)
    yield "made_with", "UnitedStats, https://github.com/laboratoriolide/unitedstats-mcp"


def _cell(sheet: Any, value: Any) -> Cell:
    if not isinstance(value, str):
        return WriteOnlyCell(sheet, value)
    if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        cell = WriteOnlyCell(sheet, datetime.fromisoformat(value))
        cell.number_format = "yyyy-mm-dd"
        return cell
    cell = WriteOnlyCell(sheet, ILLEGAL_CHARACTERS_RE.sub("", value))
    # Text that starts with '=' would otherwise run as a formula.
    cell.data_type = "s"
    return cell


def _write(book: Workbook, name: str, header: list[str], rows: list[list[Any]]) -> None:
    sheet = book.create_sheet(name[:31])
    sheet.freeze_panes = "A2"
    for i, title in enumerate(header):
        shown = [title, *(str(row[i]) for row in rows[:WIDTH_SAMPLE])]
        width = min(MAX_WIDTH, max(map(len, shown)) + 3)
        sheet.column_dimensions[get_column_letter(i + 1)].width = width
    titles = [_cell(sheet, title) for title in header]
    for cell in titles:
        cell.font = Font(bold=True)
    sheet.append(titles)
    for row in rows:
        cells = [_cell(sheet, value) for value in row]
        if name == SOURCE:
            cells[1].alignment = Alignment(wrap_text=True, vertical="top")
        sheet.append(cells)
    if rows and name != SOURCE:
        last = get_column_letter(len(header))
        sheet.auto_filter.ref = f"A1:{last}{len(rows) + 1}"


def _header(rows: Iterable[Row]) -> list[str]:
    return list(dict.fromkeys(name for row in rows for name in row))


def build(data: Row, tool_name: str, arguments: Row) -> bytes:
    book = Workbook(write_only=True)
    for name, rows in tables(data).items():
        header = _header(rows)
        _write(book, name, header, [[row.get(h) for h in header] for row in rows])
    about = [list(pair) for pair in _about(data, tool_name, arguments)]
    _write(book, SOURCE, ["field", "value"], about)
    file = BytesIO()
    book.save(file)
    return file.getvalue()
