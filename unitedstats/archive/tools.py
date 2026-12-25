import asyncio
from datetime import UTC, date, datetime, time
from functools import partial
from typing import NamedTuple

from fastmcp.tools import tool

from unitedstats.archive import store
from unitedstats.archive.files import BY_ID, FILES
from unitedstats.archive.model import ArchivedFile, Reading
from unitedstats.archive.schemas import (
    ArchivedFileInfo,
    ArchiveList,
    Copy,
    PublishedValue,
    VintageResult,
)
from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together

READ_ONLY = {"readOnlyHint": True}
MAX_PERIODS = 24
# Each copy is a download, so a full history stops at the most recent ones.
MAX_COPIES = 24
# Longer than any in the files kept.
MAX_SERIES_CHARS = 200
READING_CACHE_SECONDS = 24 * 60 * 60


class Vintage(NamedTuple):
    copy: Copy
    public_by: datetime


def vintages_of(copies: list[Copy], file_id: str) -> list[Vintage]:
    """The copies of one file, oldest first, with the moment each was public by."""
    result: list[Vintage] = []
    for copy in copies:
        if copy.file_id != file_id:
            continue
        public_by = min(copy.last_modified or copy.retrieved_at, copy.retrieved_at)
        if result:
            # The previous copy was still up then, whatever the file's own date says.
            public_by = max(public_by, result[-1].copy.last_seen_at)
        result.append(Vintage(copy, public_by))
    return result


async def _reading(
    file: ArchivedFile, copy: Copy, series_id: str, parsing: asyncio.Lock
) -> Reading | None:
    async def read() -> tuple[Reading | None]:
        content = await store.read_copy(copy)
        # One at a time: a large file takes much more memory once parsed.
        async with parsing:
            # Parsing can take a while; keep the server free meanwhile.
            return (await asyncio.to_thread(file.read, content, series_id),)

    key = f"archive|{copy.blob}|{series_id}"
    (reading,), _ = await cache.load(key, read, READING_CACHE_SECONDS)
    return reading


def choose_copies(
    vintages: list[Vintage], as_of: str | None
) -> tuple[list[Vintage], list[str]]:
    """The copies to read, and what the caller should know about the choice."""
    if as_of is None:
        dropped = len(vintages) - MAX_COPIES
        notes = (
            [f"Only the {MAX_COPIES} latest copies were read; {dropped} are older."]
            if dropped > 0
            else []
        )
        return vintages[-MAX_COPIES:], notes
    try:
        day = date.fromisoformat(as_of)
    except ValueError as exc:
        raise InvalidInput("as_of must be a date such as 2026-12-23.") from exc
    if day > datetime.now(UTC).date():
        raise InvalidInput(f"as_of is in the future: {as_of}.")
    end = datetime.combine(day, time.max, UTC)
    position = sum(v.public_by <= end for v in vintages) - 1
    if position < 0:
        raise NotFound(
            f"The archive has nothing from {as_of}: its first copy of this file dates "
            f"from {vintages[0].public_by:%Y-%m-%d}. Look for the agency's own release "
            "of that date, and do not give the current figure as the one published then."
        )
    chosen = vintages[position]
    last_seen = chosen.copy.last_seen_at
    notes = []
    if position + 1 < len(vintages):
        following = vintages[position + 1]
        if last_seen.date() < day and following.copy.last_modified is None:
            notes.append(
                f"The file changed between {last_seen:%Y-%m-%d} and "
                f"{following.public_by:%Y-%m-%d}, so a newer figure may already have "
                f"been out on {as_of}."
            )
    elif last_seen.date() < day:
        notes.append(
            f"The file was last checked on {last_seen:%Y-%m-%d}, so a newer figure may "
            f"have been out on {as_of}."
        )
    return [chosen], notes


@tool(annotations=READ_ONLY)
async def us_get_vintage(
    file_id: str,
    series_id: str,
    periods: list[str],
    as_of: str | None = None,
) -> VintageResult:
    """Get a US figure as it was published on a past date, or how it was revised.

    Agencies replace old figures when they revise them. This reads the dated copies
    this project keeps of their files. With as_of (2026-12-23) it returns the values
    public at the end of that day, UTC. Without it, it returns every value kept for
    each period, so a revision shows as two entries. Get file_id and the form of
    series_id from us_list_archive. Periods look like 2026-11, 2026-Q3 or 2026. To
    compute a change, ask for both periods with the same as_of. reproduce_code takes
    as_of too, and writes a script that reads the same copy.
    Keywords: revision, revised, vintage, originally reported, first estimate,
    previous figure, before revision, real-time data.
    """
    file = BY_ID.get(file_id)
    if file is None:
        raise InvalidInput(f"Unknown file_id. Files: {', '.join(BY_ID)}.")
    wanted = sorted(set(periods))
    if not 1 <= len(wanted) <= MAX_PERIODS:
        raise InvalidInput(f"Give 1 to {MAX_PERIODS} periods.")
    if len(series_id) > MAX_SERIES_CHARS:
        raise InvalidInput(f"series_id is too long. {file.series_help}")
    vintages = vintages_of((await store.read_index()).copies, file_id)
    if not vintages:
        raise NotFound(f"The archive has no copy of {file_id} yet.")
    try:
        chosen, warnings = choose_copies(vintages, as_of)
    except NotFound as exc:
        raise NotFound(f"{exc} {file.earlier}".strip()) from exc

    found: dict[str, list[PublishedValue]] = {period: [] for period in wanted}
    reading = None
    parsing = asyncio.Lock()
    readings = await together(
        [partial(_reading, file, v.copy, series_id, parsing) for v in chosen]
    )
    for (copy, public_by), in_copy in zip(chosen, readings, strict=True):
        if in_copy is None:
            continue
        reading = in_copy
        for period, entries in found.items():
            if period not in in_copy.values:
                continue
            value = in_copy.values[period]
            preliminary = period in in_copy.preliminary
            same = entries and (entries[-1].value, entries[-1].preliminary) == (
                value,
                preliminary,
            )
            if same:
                entries[-1].last_seen_at = copy.last_seen_at
                continue
            entries.append(
                PublishedValue(
                    period=period,
                    value=value,
                    preliminary=preliminary,
                    published_by=public_by,
                    last_seen_at=copy.last_seen_at,
                    copy_url=store.copy_location(copy),
                    copy_sha256=copy.sha256,
                )
            )
    if reading is None:
        raise NotFound(f"{series_id!r} is not in {file_id}. {file.series_help}")
    absent = [period for period in wanted if not found[period]]
    if len(absent) == len(wanted):
        raise NotFound(
            f"{series_id} has no figure for {', '.join(absent)} in the copies read. "
            f"They run from {min(reading.values)} to {max(reading.values)}."
        )
    warnings += [f"No figure for {period} in the copies read." for period in absent]
    if as_of is None:
        warnings.append(
            "Revisions made before the first copy, "
            f"{vintages[0].public_by:%Y-%m-%d}, are not included. {file.earlier}".strip()
        )

    when = f"as published on {as_of}" if as_of else "all kept versions"
    return VintageResult(
        file_id=file_id,
        series_id=series_id,
        title=reading.title,
        units=reading.units,
        as_of=as_of,
        values=[value for entries in found.values() for value in entries],
        citation=(
            f"{file.agency}, {reading.title}, series {series_id}, {when}, "
            f"{file.url}, from the copies kept by UnitedStats (Laboratorio LIDE)."
        ),
        warnings=warnings,
        provenance=Provenance(
            source="unitedstats-archive",
            url=store.index_location(),
            queried_at=datetime.now(UTC),
            cached=False,
            notice=file.notice,
        ),
    )


@tool(annotations=READ_ONLY)
async def us_list_archive() -> ArchiveList:
    """List the US agency files kept with their past versions, and since when.

    Gives the file_id and the series_id format that us_get_vintage needs.
    Keywords: archive, revisions, vintages, past versions, history of a figure.
    """
    copies = (await store.read_index()).copies
    files = []
    for file in FILES:
        kept = vintages_of(copies, file.file_id)
        files.append(
            ArchivedFileInfo(
                file_id=file.file_id,
                agency=file.agency,
                title=file.title,
                series_help=file.series_help,
                example_series=file.example_series,
                copies=len(kept),
                earliest_date=kept[0].public_by if kept else None,
                last_checked_at=kept[-1].copy.last_seen_at if kept else None,
            )
        )
    return ArchiveList(files=files)
