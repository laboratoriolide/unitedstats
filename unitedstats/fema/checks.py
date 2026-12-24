"""Reads FEMA figures again for check_answer."""

from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.fema import client

NATION = "United States"
COUNTS = ("declarations", "major_disasters", "emergencies", "fires")
AID = (
    "people_approved",
    "individual_assistance",
    "public_assistance",
    "hazard_mitigation",
    "total_assistance",
)
NO_AMOUNT = "FEMA gives no amount. That does not mean there was no aid."


def _units(field: str) -> str:
    if field in COUNTS:
        return "Declarations"
    return "Applications" if field == "people_approved" else client.UNITS


def _aid(value: float | None) -> ReadObservation:
    return ReadObservation(value, footnotes=(NO_AMOUNT,) if value is None else ())


async def _disaster(rest: str) -> tuple[ReadSeries, list[Provenance]]:
    number, name = split_id(rest, 2, "'disaster/4827/public_assistance'")
    if not number.isdigit():
        raise InvalidInput(f"{number!r} is not a disaster number, such as 4827.")
    field = pick(name, AID, "amount")
    result = await client.search_disasters(
        number, None, None, None, None, None, "newest", client.MAX_DISASTERS
    )
    found = [d for d in result.disasters if d.disaster_number == int(number)]
    if not found:
        raise InvalidInput(f"FEMA has no disaster number {number}.")
    series = ReadSeries(
        # The amounts to date, under the year of the declaration.
        {found[0].declared[:4]: _aid(getattr(found[0], field))},
        units=_units(field),
        place=found[0].state,
    )
    return series, [result.provenance]


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    form = "'total_assistance/Texas' or 'declarations/Texas/Hurricane'"
    name, rest = split_id(series_id, 2, form)
    if name.lower() == "disaster":
        return await _disaster(rest)
    field = pick(name, (*COUNTS, *AID), "FEMA figure")
    place, *kind = (part.strip() for part in rest.split("/", 1))
    national = place.lower() == NATION.lower()
    result = await client.get_totals(
        ["year"] if national else ["year", "state"],
        None if national else [place],
        None,
        None,
        kind or None,
        None,
    )
    this_year = result.provenance.queried_at.year
    rows = {row.year: row for row in result.rows}
    observations = {}
    for year in range(min(y for y in rows if y), this_year + 1):
        if year in rows:
            seen = _aid(getattr(rows[year], field))
        elif field in COUNTS:
            seen = ReadObservation(0)
        else:
            seen = _aid(None)
        if year == this_year:
            today = f"{result.provenance.queried_at:%Y-%m-%d}"
            seen = seen._replace(partial=f"the days up to {today}")
        observations[str(year)] = seen
    series = ReadSeries(
        observations,
        units=_units(field),
        place=NATION if national else result.rows[0].state,
    )
    return series, [result.provenance]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
