"""Downloads the tables of a BJS report and reads them with their standard errors."""

import asyncio
import csv
import io
import re
import zipfile
from typing import Any, NamedTuple

from openpyxl import load_workbook

from unitedstats.bjs.constants import (
    AGENCY,
    CACHE_SECONDS,
    CRIMES,
    EDITIONS,
    LICENCE,
    Edition,
)
from unitedstats.core import cache
from unitedstats.core.errors import UpstreamError
from unitedstats.core.http import Download, get_file
from unitedstats.core.models import Provenance

Rows = list[list[str]]


class Source(NamedTuple):
    # Ends of the file names: the estimates, and their standard errors.
    estimates: str
    errors: str
    title: str


# The five reports number their tables alike. Titles are checked all the same.
SOURCES = {
    "violent": Source("t01", "at02", "Number and rate of violent victimizations"),
    "property": Source("t02", "at03", "Number and rate of property victimizations"),
    "reported": Source("t04", "at05", "Percent of victimizations reported to police"),
    "groups": Source(
        "t03",
        "at04",
        "Rate of violent victimization, by type of crime and demographic "
        "characteristics of victims",
    ),
    "residence": Source(
        "t08", "at09", "Rate of victimization, by type of crime and location"
    ),
    "trend": Source(
        "at01",
        "at01",
        "Rate of violent victimization and violent victimization reported to police",
    ),
}
# The preliminary report has one table with every standard error.
ONE_TABLE_OF_ERRORS = "at01"
YEAR = re.compile(r"((?:19|20)\d\d)(\*?)")
MARKS = {"\N{DAGGER}": 95, "\N{DOUBLE DAGGER}": 90}


class Figure(NamedTuple):
    value: float | None
    error: float | None
    # Level at which BJS found it different from the comparison year. 0: it did not.
    significant: int
    caution: bool


class Key(NamedTuple):
    section: str
    label: str
    column: str
    year: int


class Table(NamedTuple):
    # The year marked with an asterisk.
    comparison: int | None
    figures: dict[Key, Figure]


class Report(NamedTuple):
    year: int
    edition: Edition
    download: Download
    cached: bool
    files: dict[str, Rows]


def provenance(report: Report) -> Provenance:
    return Provenance(
        source="bjs",
        url=report.edition.file,
        queried_at=report.download.retrieved_at,
        cached=report.cached,
        licence=LICENCE,
    )


def cite(report: Report, *names: str) -> str:
    # "Table 1", "Appendix table 2".
    tables = [
        found[0].lower()
        for name in names
        for part in dict.fromkeys(_names(report.edition, name))
        if (found := re.match(r"(?i)(?:appendix )?table \d+", report.files[part][2][0]))
    ]
    edition = report.edition
    return (
        f"{AGENCY}, {edition.title} ({edition.number}), {', '.join(tables)}, "
        f"{edition.page}, retrieved {report.download.retrieved_at:%Y-%m-%d}."
    )


def _rows(name: str, content: bytes) -> Rows:
    if name.endswith(".xlsx"):
        sheet = load_workbook(io.BytesIO(content), data_only=True).worksheets[0]
        cells: Any = sheet.iter_rows(values_only=True)
        rows = [["" if c is None else str(c) for c in row] for row in cells]
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Most of them, even within one zip file.
            text = content.decode("cp1252")
        rows = list(csv.reader(io.StringIO(text)))
    return [[" ".join(cell.split()) for cell in row] for row in rows]


def _unzip(content: bytes, edition: Edition) -> dict[str, Rows]:
    """The tables by the end of their names: 't01', 'at02'."""
    files = {}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for name in archive.namelist():
                short = name.rsplit("/", 1)[-1].lower()
                if short.startswith(edition.prefix) and short.endswith(
                    (".csv", ".xlsx")
                ):
                    end = short.removeprefix(edition.prefix).split(".")[0]
                    files[end] = _rows(short, archive.read(name))
    except Exception as exc:
        # openpyxl raises many kinds of error on a file it cannot read.
        raise UpstreamError(
            f"The tables of {edition.title} cannot be read: {exc!r}"
        ) from exc
    return files


async def load(year: int) -> Report:
    edition = EDITIONS[year]

    async def make() -> tuple[Download, dict[str, Rows]]:
        download = await get_file(edition.file)
        files = await asyncio.to_thread(_unzip, download.content, edition)
        return download._replace(content=b""), files

    (download, files), cached = await cache.load(edition.file, make, CACHE_SECONDS)
    return Report(year, edition, download, cached, files)


def _names(edition: Edition, name: str) -> tuple[str, str]:
    source = SOURCES[name]
    if edition.survey == "redesigned":
        return source.estimates, ONE_TABLE_OF_ERRORS
    return source.estimates, source.errors


def table_files(edition: Edition, name: str) -> tuple[str, str]:
    """The files in the zip with a table and its standard errors."""
    ending = ".xlsx" if edition.survey == "redesigned" else ".csv"
    estimates, errors = _names(edition, name)
    return f"{edition.prefix}{estimates}{ending}", f"{edition.prefix}{errors}{ending}"


def _label(text: str) -> str:
    """Without the letters of its notes: 'Robbery/c', or 'Robberyc' in a workbook."""
    text = re.sub(r"/[a-z](,[a-z])*$", "", text)
    return text[:-1] if text not in CRIMES and text[:-1] in CRIMES else text


def _number(text: str) -> float | None:
    return None if text in ("", "--") else float(text.replace(",", ""))


def _column(text: str) -> str:
    if text.startswith("Rate per"):
        return "rate"
    return "number" if text == "Number" else _label(text)


def _read(rows: Rows) -> Table:
    """The figures under the line of years. Marks are in the cells after a figure."""
    start = next(
        i for i, row in enumerate(rows) if sum(bool(YEAR.fullmatch(c)) for c in row) > 1
    )
    years = [(j, m) for j, c in enumerate(rows[start]) if (m := YEAR.fullmatch(c))]
    comparison = next((int(m[1]) for _, m in years if m[2]), None)
    columns: list[tuple[int, str, int]] = []
    body = start + 1
    if "Number" in rows[body]:
        # Each year has a number and a rate.
        for j, cell in enumerate(rows[body]):
            if j >= years[0][0] and cell:
                year = [int(m[1]) for k, m in years if k <= j][-1]
                columns.append((j, _column(cell), year))
        body += 1
    else:
        # The line above says what the years are of, unless it is the title.
        above = [(j, c) for j, c in enumerate(rows[start - 1]) if j and c]
        for j, m in years:
            over = [c for k, c in above if k <= j]
            columns.append((j, _column(over[-1]) if over else "", int(m[1])))
    figures: dict[Key, Figure] = {}
    section = ""
    for row in rows[body:]:
        label = next((c for c in row[: columns[0][0]] if c), "")
        if re.match(r"Note:|Source:|\*|\w/", label):
            break
        if not any(row[columns[0][0] :]):
            section = label or section
            continue
        ends = [j for j, _, _ in columns[1:]] + [len(row)]
        for (j, column, year), end in zip(columns, ends, strict=True):
            marks = "".join(row[j + 1 : end])
            level = next((n for mark, n in MARKS.items() if mark in marks), 0)
            key = Key(section, _label(label), column, year)
            figures[key] = Figure(_number(row[j]), None, level, "!" in marks)
    return Table(comparison, figures)


def _trend(rows: Rows) -> Table:
    """One line per year, with the rate of all violent crime and of the reported one."""
    start = next(i for i, row in enumerate(rows) if row[0] == "Year")
    header = rows[start]
    starts = [j for j, c in enumerate(header) if c.startswith("Rate per")]
    errors = [j for j, c in enumerate(header) if c == "Standard error"]
    comparison = None
    figures = {}
    for row in rows[start + 1 :]:
        if not (match := YEAR.fullmatch(row[0])):
            break
        year = int(match[1])
        comparison = year if match[2] else comparison
        for label, j, k in zip(("total", "reported"), starts, errors, strict=True):
            marks = "".join(row[j + 1 : k])
            level = next((n for mark, n in MARKS.items() if mark in marks), 0)
            figures[Key("", label, "rate", year)] = Figure(
                _number(row[j]), _number(row[k]), level, "!" in marks
            )
    return Table(comparison, figures)


def _total(key: Key) -> Key:
    # The reports for 2021 to 2023 call the total of the property table only "Total".
    if key.label == "Total" and key.column in ("number", "rate"):
        return key._replace(label="Total property crime")
    return key


def table(report: Report, name: str) -> Table:
    """A table with the standard error of each figure."""
    estimates, errors = _names(report.edition, name)
    try:
        rows = report.files[estimates]
        if SOURCES[name].title not in rows[2][0] or str(report.year) not in rows[2][0]:
            raise ValueError(f"{estimates} is {rows[2][0]!r}")
        if name == "trend":
            found = _trend(rows)
            figures = found.figures
        else:
            found = _read(rows)
            known = {
                key._replace(section=""): figure.value
                for key, figure in _read(report.files[errors]).figures.items()
            }
            # Labels do not repeat across sections, and a missing one is an error.
            figures = {
                _total(key): figure._replace(error=known[key._replace(section="")])
                for key, figure in found.figures.items()
            }
        if found.comparison != report.year:
            raise ValueError(f"{estimates} compares with {found.comparison}")
    except (ValueError, LookupError, StopIteration) as exc:
        raise UpstreamError(
            f"A table of {report.edition.title} has an unexpected layout: {exc!r}"
        ) from exc
    return Table(found.comparison, figures)
