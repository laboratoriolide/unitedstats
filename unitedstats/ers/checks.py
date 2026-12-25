"""Reads USDA Economic Research Service figures again for check_answer."""

from typing import cast

from unitedstats.answer_check.reading import read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.ers import farm, food, security
from unitedstats.ers.constants import FIRST_FOOD_YEAR, NATION, Stage

FORM = "'food/consumer/Eggs', 'farm/FIANTFI--P/Texas' or 'security/food_insecure/Texas'"
FIRST_FARM_YEAR = 1910
FIRST_SECURITY_YEAR = 2001


async def _food(stage: str, item: str) -> tuple[ReadSeries, list[Provenance]]:
    if stage not in ("consumer", "producer"):
        raise InvalidInput(f"{stage!r} is not consumer or producer.")
    result = await food.get_prices([item], cast(Stage, stage), FIRST_FOOD_YEAR)
    if len(result.items) > 1:
        names = ", ".join(price.item for price in result.items)
        raise InvalidInput(f"{item!r} fits {names}. Choose one.")
    price = result.items[0]
    observations = {
        str(f.year): ReadObservation(f.midpoint, forecast=True) for f in price.forecasts
    } | {str(a.year): ReadObservation(a.percent_change) for a in price.annual}
    return ReadSeries(observations, units="Percent", place=NATION), [result.provenance]


async def _farm(series_id: str, place: str) -> tuple[ReadSeries, list[Provenance]]:
    result = await farm.get_series([series_id], [place], FIRST_FARM_YEAR)
    found = result.series[0]
    observations = {
        str(o.year): ReadObservation(o.value, forecast=o.forecast)
        for o in found.observations
    }
    series = ReadSeries(observations, units=found.units, place=found.place)
    return series, [result.provenance]


async def _security(measure: str, place: str) -> tuple[ReadSeries, list[Provenance]]:
    if measure not in ("food_insecure", "very_low"):
        raise InvalidInput(f"{measure!r} is not food_insecure or very_low.")
    results = [await security.get_security([place], None, FIRST_SECURITY_YEAR)]
    if all(row.place == NATION for row in results[0].rows):
        # The nation is also in the state table, as averages of three years.
        states = await security.get_security(["Texas"], None, FIRST_SECURITY_YEAR)
        results.append(states)
        name = NATION
    else:
        name = next(row.place for row in results[0].rows if row.place != NATION)
    observations = {
        row.period: ReadObservation(
            row.food_insecure_percent, margin_of_error=row.food_insecure_margin_of_error
        )
        if measure == "food_insecure"
        else ReadObservation(
            row.very_low_food_security_percent,
            margin_of_error=row.very_low_margin_of_error,
        )
        for result in results
        for row in result.rows
        if row.place == name
    }
    return ReadSeries(observations, units="Percent", place=name), [
        results[0].provenance
    ]


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    kind, which, name = split_id(series_id, 3, FORM)
    readers = {"food": _food, "farm": _farm, "security": _security}
    if kind not in readers:
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {FORM}.")
    return await readers[kind](which, name)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
