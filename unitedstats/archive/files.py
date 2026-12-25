"""Every file the daily job keeps. Add an agency's ARCHIVED tuple here."""

from unitedstats.archive.model import ArchivedFile
from unitedstats.bls.archive import ARCHIVED as BLS
from unitedstats.census.archive import ARCHIVED as CENSUS
from unitedstats.fhfa.archive import ARCHIVED as FHFA
from unitedstats.frb.archive import ARCHIVED as FRB
from unitedstats.noaa.archive import ARCHIVED as NOAA

FILES: tuple[ArchivedFile, ...] = (*BLS, *CENSUS, *FHFA, *FRB, *NOAA)
BY_ID = {f.file_id: f for f in FILES}
