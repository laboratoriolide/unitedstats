"""State accounts, from the zip files on BEA's regional download page.

Each table is a CSV with one row per area and line and one column per period, then a
few lines of notes. Its footnotes are in an HTML file next to it.
"""

import asyncio
import csv
import html
import io
import re
import zipfile
from typing import NamedTuple

from unitedstats.bea import constants, request
from unitedstats.bea.files import fetch, provenance
from unitedstats.bea.schemas import (
    Area,
    LineInfo,
    StateObservation,
    StateResult,
    TableLines,
)
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError

ID_COLUMNS = [
    "GeoFIPS",
    "GeoName",
    "Region",
    "TableName",
    "LineCode",
    "IndustryClassification",
    "Description",
    "Unit",
]


class Table(NamedTuple):
    title: str
    last_updated: str | None
    footnotes: dict[str, str]  # '1' or '(NA)' -> text
    title_note: str | None  # the footnote number on the title
    periods: list[str]
    rows: list[list[str]]


def read_table(content: bytes, table: str) -> Table:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise UpstreamError(f"BEA's file for {table} is not a zip file.") from exc
    # State-only tables end in _STATE; the rest have one file with every area.
    pattern = re.compile(rf"{table}_(_ALL_AREAS|STATE)_\d{{4}}_\d{{4}}\.csv")
    name = next((n for n in archive.namelist() if pattern.fullmatch(n)), None)
    if name is None:
        raise NotFound(f"BEA's zip file has no table {table}.")
    lines = csv.reader(
        io.StringIO(archive.read(name).decode("utf-8-sig")), skipinitialspace=True
    )
    header = next(lines, [])
    if header[:8] != ID_COLUMNS:
        raise UpstreamError(f"BEA's table {table} has changed its layout.")
    rows, notes = [], []
    for row in lines:
        if len(row) == len(header):
            rows.append(row)
        elif row:
            notes.append(row[0].strip())

    title = next((n for n in notes if n.startswith(f"{table}: ")), f"{table}: ")
    title = title.removeprefix(f"{table}: ")
    marker = re.search(r"\s(\d+)\.$", title)
    page = f"{table}__Footnotes.html"
    text = archive.read(page).decode("utf-8-sig") if page in archive.namelist() else ""
    footnotes = {
        key: " ".join(html.unescape(note).split())
        for key, note in re.findall(
            r"(?s)<LI>\s*(\d+|\([A-Z]+\))\.?&nbsp;(.*?)</LI>", text
        )
    }
    updated = next((n for n in notes if n.startswith("Last updated: ")), "")
    return Table(
        title=title[: marker.start()] if marker else title,
        last_updated=" ".join(updated.removeprefix("Last updated: ").split()) or None,
        footnotes=footnotes,
        title_note=marker[1] if marker else None,
        periods=[p.replace(":", "-") for p in header[8:]],
        rows=rows,
    )


def split_label(text: str) -> tuple[str, str | None]:
    """'Real PCE 3/' -> ('Real PCE', '3'), the number of its footnote."""
    match = re.fullmatch(r"\s*(.*?)(?:\s+(\d+)/)?\s*", text)
    return (match[1], match[2]) if match else (text.strip(), None)


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _change(new: float | None, old: float | None) -> float | None:
    if new is None or old is None or old <= 0:
        return None
    return round(100 * (new / old - 1), 1)


async def _table(table: str) -> tuple[str, str, Table]:
    table, zip_name = request.regional_table(table)
    url = f"{constants.REGIONAL_URL}{zip_name}.zip"
    file, _ = await fetch(url)
    return table, url, await asyncio.to_thread(read_table, file.content, table)


async def get_lines(table: str) -> TableLines:
    table, url, data = await _table(table)
    file, cached = await fetch(url)
    lines = {
        int(row[4]): LineInfo(
            line=int(row[4]), label=split_label(row[6])[0], units=row[7]
        )
        for row in data.rows
    }
    return TableLines(
        table=table,
        title=data.title,
        lines=list(lines.values()),
        provenance=provenance(url, file, cached),
    )


async def get_states(
    table: str,
    line: int,
    states: list[str] | None,
    window: request.Window,
    percent_change: bool,
) -> StateResult:
    wanted = request.areas(states)
    table, url, data = await _table(table)
    file, cached = await fetch(url)
    # An asterisk after the name points to a note about Alaska and Hawaii.
    rows = {
        row[1].rstrip(" *"): row for row in data.rows if row[4].strip() == str(line)
    }
    if not rows:
        raise InvalidInput(f"{table} has no line {line}. bea_list_lines shows them.")
    first = next(iter(rows.values()))
    label, marker = split_label(first[6])
    units = first[7]
    if percent_change and units.startswith("Percent"):
        raise InvalidInput(f"Line {line} of {table} is already a change or a share.")

    kept = window.keep(data.periods)
    if not kept:
        raise NotFound(f"{table} covers {data.periods[0]} to {data.periods[-1]}.")
    names = wanted or [n for n in rows if n in constants.STATES.values()]
    if len(names) * len(kept) > constants.MAX_VALUES:
        raise InvalidInput(
            f"That is {len(names) * len(kept):,} values; the limit is "
            f"{constants.MAX_VALUES:,}. Choose states or fewer periods."
        )

    codes = set()
    areas = []
    for name in names:
        if name not in rows:
            continue
        cells = [c.strip() for c in rows[name][8:]]
        observations = []
        for p in kept:
            i = data.periods.index(p)
            value = _number(cells[i])
            if value is None:
                codes.add(cells[i])
            observations.append(
                StateObservation(
                    period=p,
                    value=value,
                    percent_change=_change(value, _number(cells[i - 1]))
                    if percent_change and i
                    else None,
                    note=cells[i] if value is None else None,
                )
            )
        areas.append(Area(area=name, observations=observations))
    if not areas:
        raise NotFound(f"{table} has no data for {', '.join(names)}.")
    if wanted is None:

        def rank(area: Area) -> tuple[bool, float]:
            value = area.observations[0].value
            return area.area != "United States", -value if value is not None else 1e99

        areas.sort(key=rank)

    warnings = [f"{table} has no data for {n}." for n in names if n not in rows]
    if len(kept) > 1 or percent_change:
        if "RPPs" in label:
            warnings.append(
                "Each year's price parities are relative to that year's US average, so "
                "a change between years is not inflation. For that use SAIRPD."
            )
        if table.startswith("SQ") and percent_change:
            warnings.append(
                "percent_change is the change over one quarter, not the annual rate "
                "BEA uses in its headlines."
            )
    notes = [data.footnotes.get(n or "") for n in (data.title_note, marker)]
    notes += [
        f"{c} {data.footnotes.get(c, 'BEA prints no number')}" for c in sorted(codes)
    ]
    return StateResult(
        table=table,
        title=data.title,
        line=line,
        label=label,
        units=units,
        last_updated=data.last_updated,
        footnotes=[n for n in notes if n],
        areas=areas,
        citation=(
            f"U.S. Bureau of Economic Analysis, {table}: {data.title}, line {line}, "
            f"last updated {(data.last_updated or 'on an unknown date').split('--')[0]}"
            f", {url}, retrieved {file.retrieved_at:%Y-%m-%d}."
        ).replace(".,", ","),
        warnings=warnings,
        provenance=provenance(url, file, cached),
    )
