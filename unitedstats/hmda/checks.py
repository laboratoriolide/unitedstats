"""Reads home loan figures again for check_answer."""

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import NotFound
from unitedstats.core.models import Provenance
from unitedstats.hmda import client
from unitedstats.hmda.constants import FIRST_YEAR, GROUPS, Group

UNITS = {
    "applications": "Applications",
    "originated": "Loans",
    "originated_amount": "U.S. dollars",
    "approved_not_accepted": "Applications",
    "denied": "Applications",
    "withdrawn": "Applications",
    "incomplete": "Applications",
    "denial_rate": "Percent",
}
FORM = "'denial_rate/Texas' or 'denial_rate/race/Asian/Texas'"
RATE = (
    "This is the share of the applications that lenders decided on. The answer must "
    "say that it leaves out withdrawn and incomplete ones."
)


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    name, place = split_id(series_id, 2, FORM)
    measure = pick(name, UNITS, "home loan figure")
    by: Group | None = None
    group = None
    kinds: dict[str, Group] = {kind: kind for kind in GROUPS}
    if place.split("/")[0].strip().lower() in kinds:
        kind, name, place = split_id(place, 3, FORM)
        by = kinds[pick(kind, kinds, "group")]
        group = pick(name, GROUPS[by][1].values(), by.replace("_", " "))
    years = {parts(period).year for period in wanted.periods}
    if wanted.changes:
        years |= {year - 1 for year in years}
    years = {year for year in years if FIRST_YEAR <= year < client.today().year}
    observations = {}
    provenance = []
    area = None
    for year in sorted(years | {client.newest_year()}):
        try:
            result = await client.get_home_loans([place], by, year, year)
        except NotFound:
            continue
        row = next(row for row in result.rows if row.group == group)
        observations[str(year)] = ReadObservation(
            getattr(row, measure), preliminary=year >= client.first_open_year()
        )
        area = row.place
        provenance.append(result.provenance)
    if area is None:
        raise NotFound(f"HMDA has no applications for {place!r} in those years.")
    series = ReadSeries(
        observations,
        units=UNITS[measure],
        place=area,
        note=RATE if measure == "denial_rate" else None,
    )
    return series, provenance


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
