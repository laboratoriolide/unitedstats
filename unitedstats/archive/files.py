"""Every file the daily job keeps. Add an agency's ARCHIVED tuple here."""

from unitedstats.archive.model import ArchivedFile
from unitedstats.bls.archive import ARCHIVED as BLS

FILES: tuple[ArchivedFile, ...] = (*BLS,)
BY_ID = {f.file_id: f for f in FILES}
