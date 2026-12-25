"""Reads DHS and CBP figures again for check_answer."""

from typing import get_args

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.census.questions import states
from unitedstats.core.models import Provenance
from unitedstats.dhs import encounters, yearbook
from unitedstats.dhs.constants import BORDERS, TABLES, Border

CLASS = "green-card-class"
COUNTS = ("encounters", *(t.lower() for t in encounters.TYPES))
NOT_PRINTED = "DHS prints no number for it."


def _place(country: str) -> str | None:
    # Every figure is for the whole country, whatever the person's origin. A question
    # about people from Georgia does not name the state.
    return None if states(country) else "United States"


def _persons(value: int | None) -> ReadObservation:
    return ReadObservation(value, footnotes=(NOT_PRINTED,) if value is None else ())


async def _classes(rest: str) -> tuple[ReadSeries, list[Provenance]]:
    name, country = split_id(rest, 2, f"'{CLASS}/Refugees and asylees/Ecuador'")
    result = await yearbook.get_classes([country])
    found = result.countries[0]
    value = found.persons[pick(name, found.persons, "class of admission")]
    series = ReadSeries(
        {f"FY{result.fiscal_year}": _persons(value)},
        units="People",
        place=_place(found.country),
        partners=(found.country, country),
    )
    return series, [result.provenance]


async def _encounters(
    field: str, rest: str, wanted: Wanted
) -> tuple[ReadSeries, list[Provenance]]:
    name, citizenship = split_id(rest, 2, "'encounters/southwest/Ecuador'")
    chosen = pick(name, BORDERS, "border")
    border: Border = next(b for b in get_args(Border) if b == chosen)
    # The file by default starts three years back; read more only if it is needed.
    years = [parts(period).year - 1 for period in wanted.periods]
    start = max(await encounters.first_year(), min(years)) if years else None
    observations: dict[str, ReadObservation] = {}
    frequencies: tuple[encounters.Frequency, ...] = ("fiscal_year", "month")
    for frequency in frequencies:
        result = await encounters.get_encounters(
            [citizenship], border, frequency, start
        )
        found = result.citizenships[0]
        observations |= {
            o.period: ReadObservation(getattr(o, field), partial=o.months)
            for o in found.observations
        }
    series = ReadSeries(
        observations,
        units="Encounters",
        place=_place(found.citizenship),
        partners=(found.citizenship, citizenship, f"{border} border"),
    )
    return series, [result.provenance]


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    kinds = (*TABLES, CLASS, *COUNTS)
    form = "one of these, a slash and the rest: " + ", ".join(kinds)
    name, rest = split_id(series_id, 2, form)
    kind = pick(name, kinds, "kind of DHS series")
    if kind == CLASS:
        return await _classes(rest)
    if kind in COUNTS:
        return await _encounters(kind, rest, wanted)
    measure = next(m for m in TABLES if m == kind)
    result = await yearbook.get_years(measure, [rest], None, None)
    found = result.countries[0]
    series = ReadSeries(
        {f"FY{v.fiscal_year}": _persons(v.persons) for v in found.values},
        units="People",
        place=_place(found.country),
        partners=(found.country, rest),
    )
    return series, [result.provenance]


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
