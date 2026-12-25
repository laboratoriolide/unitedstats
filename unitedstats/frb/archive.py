"""G.17 and G.19 revise past months, so a copy of each file is kept.

The G.17 file is about 9 MB and changes once a month, and at the annual revision.
H.15 is not kept: market rates are not revised, and its file changes every business day.
"""

from unitedstats.archive.model import ArchivedFile, Reading
from unitedstats.frb import constants
from unitedstats.frb.constants import RELEASES, ReleaseId
from unitedstats.frb.parse import parse


def _read(content: bytes, series_id: str) -> Reading | None:
    name = series_id.strip().upper()
    series = parse(content, only=name).get(name)
    if series is None:
        return None
    return Reading(title=series.title, units=series.units, values=series.values)


def _file(file_id: str, release: ReleaseId, example: str) -> ArchivedFile:
    return ArchivedFile(
        file_id=file_id,
        agency=constants.AGENCY,
        title=RELEASES[release].title,
        url=RELEASES[release].url,
        read=_read,
        example_series=example,
        series_help="A series name from frb_search_series.",
    )


ARCHIVED = (
    _file("frb-g17", "G17", "IP.B50001.S"),
    _file("frb-g19", "G19", "DTCTL.M"),
)
