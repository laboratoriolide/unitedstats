"""Every file the daily job keeps. Add an agency's ARCHIVED tuple here."""

from unitedstats.archive.model import ArchivedFile
from unitedstats.bls.archive import ARCHIVED as BLS
from unitedstats.fhfa.archive import ARCHIVED as FHFA

FILES: tuple[ArchivedFile, ...] = (*BLS, *FHFA)
BY_ID = {f.file_id: f for f in FILES}
