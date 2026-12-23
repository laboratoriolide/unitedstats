"""Every file the daily job keeps. Add an agency's ARCHIVED tuple here."""

from unitedstats.archive.model import ArchivedFile
from unitedstats.bls.archive import ARCHIVED as BLS
from unitedstats.census.archive import ARCHIVED as CENSUS

FILES: tuple[ArchivedFile, ...] = (*BLS, *CENSUS)
BY_ID = {f.file_id: f for f in FILES}
