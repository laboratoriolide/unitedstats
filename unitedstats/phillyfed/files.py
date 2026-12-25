"""Reads the files of the Real-Time Data Set for Macroeconomists.

Each file has one series. A row is a month or a quarter, and a column is the whole
series as it stood in one month, its vintage.
"""

import io
import re
import zipfile
from array import array
from itertools import pairwise
from math import nan
from typing import NamedTuple

from openpyxl import load_workbook

from unitedstats.core.errors import InvalidInput, UpstreamError

MONTH = re.compile(r"(?:19|20)\d\d-(?:0[1-9]|1[0-2])")
ROW = re.compile(r"(\d{4}):(Q[1-4]|\d\d)")
MISSING = "#N/A"


class Table(NamedTuple):
    # '2026-09' or '2026-Q3', with none skipped.
    periods: tuple[str, ...]
    # Vintage -> value in each of `periods`, NaN where it has none.
    vintages: dict[str, array[float]]


def shift(month: str, steps: int) -> str:
    count = int(month[:4]) * 12 + int(month[5:]) - 1 + steps
    return f"{count // 12}-{count % 12 + 1:02d}"


def shift_quarter(quarter: str, steps: int) -> str:
    count = int(quarter[:4]) * 4 + int(quarter[-1]) - 1 + steps
    return f"{count // 4}-Q{count % 4 + 1}"


def check_as_of(as_of: str | None) -> None:
    if as_of is not None and not MONTH.fullmatch(as_of):
        raise InvalidInput(
            f"as_of is a month, such as 2026-11, not {as_of!r}. The file does not have "
            "the day."
        )


def without_properties(content: bytes) -> io.BytesIO:
    """The workbook without its title and dates.

    The files write them in a form that openpyxl refuses, and then it reads nothing.
    """
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            if name != "docProps/core.xml":
                new.writestr(name, old.read(name))
    out.seek(0)
    return out


def _vintage(heading: object, variable: str) -> str:
    match = re.fullmatch(rf"{variable}(\d\d)M(\d{{1,2}})", str(heading))
    if match is None:
        raise ValueError(f"unknown column {heading!r}")
    year = int(match[1])
    # The first vintages are of 1964 and 1965.
    return f"{1900 + year if year >= 64 else 2000 + year}-{int(match[2]):02d}"


def _period(text: object) -> str:
    match = ROW.fullmatch(str(text))
    if match is None:
        raise ValueError(f"unknown row {text!r}")
    return f"{match[1]}-{match[2]}"


def _number(value: object) -> float:
    if value is None or value == MISSING:
        return nan
    if isinstance(value, int | float):
        return float(value)
    raise ValueError(f"unknown value {value!r}")


def parse(content: bytes, variable: str) -> Table:
    try:
        book = load_workbook(
            without_properties(content), read_only=True, data_only=True
        )
        rows = book.worksheets[0].iter_rows(values_only=True)
        names = [_vintage(heading, variable) for heading in next(rows)[1:] if heading]
        columns = [array("d") for _ in names]
        periods = []
        for row in rows:
            if row[0] is None:
                continue
            periods.append(_period(row[0]))
            for column, value in zip(columns, row[1 : len(names) + 1], strict=True):
                column.append(_number(value))
        step = shift_quarter if periods and "Q" in periods[0] else shift
        for what, found, move in (("columns", names, shift), ("rows", periods, step)):
            if not found or any(move(a, 1) != b for a, b in pairwise(found)):
                raise ValueError(f"the {what} skip a period")
    except Exception as exc:
        # openpyxl raises many kinds of error on a file it cannot read.
        raise UpstreamError(
            f"The Philadelphia Fed's {variable} file has an unexpected layout: {exc!r}"
        ) from exc
    return Table(tuple(periods), dict(zip(names, columns, strict=True)))
