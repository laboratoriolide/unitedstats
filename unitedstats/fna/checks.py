"""Reads SNAP figures again for check_answer."""

from typing import Literal, NamedTuple

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.fna import snap
from unitedstats.fna.constants import NATION
from unitedstats.fna.files import load_costs, load_monthly, provenance

FORM = "'snap/persons/Texas' or 'snap-costs/total_costs'"
PER_PERSON = "U.S. dollars per person per month"
Read = tuple[ReadSeries, list[Provenance]]
Yearly = Literal["average", "sum", "unknown"]


class Measure(NamedTuple):
    field: str
    units: str


SNAP = {
    "persons": Measure("persons", "People"),
    "households": Measure("households", "Households"),
    "benefits": Measure("benefits", "U.S. dollars"),
    "benefit_per_person": Measure("per_person", PER_PERSON),
    "benefit_per_household": Measure(
        "per_household", "U.S. dollars per household per month"
    ),
}
# How a calendar year comes from its months.
YEARLY: dict[str, Yearly] = {
    "persons": "average",
    "households": "average",
    "benefits": "sum",
}
COSTS = {
    "persons": Measure("persons_thousands", "Thousands of people"),
    "benefit_per_person": Measure("per_person", PER_PERSON),
    "benefits": Measure("benefits", "Millions of U.S. dollars"),
    "other_costs": Measure("other", "Millions of U.S. dollars"),
    "total_costs": Measure("total", "Millions of U.S. dollars"),
}


def _years(wanted: Wanted, newest: int) -> set[int]:
    """The fiscal years that hold the periods asked for and those before them."""
    years = {newest, newest - 1}
    for period in wanted.periods:
        year, _, _ = parts(period)
        # A calendar year or an autumn month reaches into the next fiscal year.
        years |= {year - 1, year, year + 1}
    return years


async def _snap(name: str, place: str, wanted: Wanted) -> Read:
    measure = SNAP[pick(name, SNAP, "SNAP measure")]
    names = snap.resolve_places([place])
    if len(names) > 1:
        raise InvalidInput(f"Give one place, not {place!r}.")
    file, members = await load_monthly()
    observations: dict[str, ReadObservation] = {}
    newest = max(members)
    for year in sorted(_years(wanted, newest) & set(members)):
        _, _, read = await snap.read_years(year, year)
        for period, found in read[year].places[names[0]].items():
            short = period.startswith("FY") and found.months < 12
            observations[period] = ReadObservation(
                getattr(found, measure.field),
                preliminary=year == newest,
                partial=f"{found.months} of its 12 months" if short else None,
            )
    series = ReadSeries(
        observations,
        units=measure.units,
        place=names[0],
        yearly=YEARLY.get(measure.field, "unknown"),
    )
    return series, [provenance(file)]


async def _costs(name: str) -> Read:
    measure = COSTS[pick(name, COSTS, "SNAP cost")]
    file, costs = await load_costs()
    observations = {
        f"FY{year}": ReadObservation(getattr(cost, measure.field))
        for year, cost in costs.years.items()
    }
    series = ReadSeries(observations, units=measure.units, place=NATION)
    return series, [provenance(file)]


async def _read(series_id: str, wanted: Wanted) -> Read:
    kind, rest = split_id(series_id, 2, FORM)
    if kind == "snap-costs":
        return await _costs(rest)
    if kind != "snap":
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {FORM}.")
    measure, place = split_id(rest, 2, FORM)
    return await _snap(measure, place, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
