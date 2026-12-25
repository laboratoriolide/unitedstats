"""How an agency describes a file to keep.

An agency module defines `ARCHIVED`, a tuple of ArchivedFile, and
unitedstats/archive/files.py lists it. The daily job then keeps a copy of each file
whenever it changes, and us_get_vintage reads figures out of those copies.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from unitedstats.core.http import Download, get_file


@dataclass(frozen=True)
class Reading:
    """One series as it stands in one copy of a file."""

    title: str
    units: str | None
    # Period -> value, None where the agency prints no number. Periods are written
    # '2026-11', '2026-Q3', '2026-H1' or '2026'.
    values: dict[str, float | None]
    preliminary: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class ArchivedFile:
    # Permanent name, lowercase letters, digits and hyphens: 'census-trade-country'.
    # Never reuse or rename one, since every kept copy is filed under it.
    file_id: str
    agency: str
    title: str
    # The address people can open. The default download reads it too.
    url: str
    # Finds one series in the file's bytes; None if the file does not have it.
    # The caller chooses series_id, so do not build a path or a pattern from it.
    # It must keep reading old copies after the agency changes the layout.
    read: Callable[[bytes, str], Reading | None]
    # A series that is always in the file. The daily job reads it from each new copy
    # to notice a changed layout.
    example_series: str
    # What series_id means in this file, for the caller.
    series_help: str
    # A statement the agency requires with its data.
    notice: str | None = None
    # Only for sources that are not a plain file at `url`.
    fetch: Callable[[], Awaitable[Download]] | None = None
    # Where figures from before the first copy are, for the caller.
    earlier: str = ""

    async def download(self) -> Download:
        return await (self.fetch() if self.fetch else get_file(self.url))
