"""Reads USAspending figures again for check_answer."""

import re
from datetime import date, timedelta
from typing import NamedTuple

from unitedstats.answer_check.periods import first_year, parts, period_end
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.census.questions import states
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.usaspending import client, places
from unitedstats.usaspending.constants import (
    DEFENSE,
    DEFENSE_LAG_DAYS,
    FIRST_YEAR,
    KINDS,
    Frequency,
    Location,
)

NATION = "United States"
FORM = (
    "'total/all', 'contracts/agency/NASA', 'total/country/Ecuador', "
    "'grants/recipient-state/Texas' or 'total/agency/USAID/country/Ecuador'"
)
FILTERS = ("agency", "state", "country", "recipient-state", "recipient-country")
DEFENSE_AWARDS = ("total", "contracts", "contract_vehicles")


def _period(label: str) -> str:
    """'FY2025 Q1' -> '2024-Q4'. The others are already as the figures write them."""
    if quarter := re.fullmatch(r"FY(\d{4}) Q([1-4])", label):
        year, number = int(quarter[1]), int(quarter[2])
        return f"{year - 1}-Q4" if number == 1 else f"{year}-Q{number - 1}"
    return label


def _filters(rest: str) -> dict[str, str]:
    if rest.lower() == "all":
        return {}
    names = [part.strip() for part in rest.split("/")]
    if len(names) % 2 or not all(names):
        raise InvalidInput(f"{rest!r} is not a series_id. Write it as {FORM}.")
    chosen = {
        pick(key, FILTERS, "filter"): value
        for key, value in zip(names[::2], names[1::2], strict=True)
    }
    if len(chosen.keys() - {"agency"}) > 1:
        raise InvalidInput("Give one state or country.")
    return chosen


class Chosen(NamedTuple):
    agency: str | None
    state: str | None
    country: str | None
    location: Location


def read_id(series_id: str) -> tuple[str, Chosen]:
    """The kind of award, and which ones."""
    name, rest = split_id(series_id, 2, FORM)
    field = pick(name, ("total", *KINDS), "kind of award")
    chosen = _filters(rest)
    recipient = any(key.startswith("recipient") for key in chosen)
    return field, Chosen(
        agency=chosen.get("agency"),
        state=chosen.get("state") or chosen.get("recipient-state"),
        country=chosen.get("country") or chosen.get("recipient-country"),
        location="recipient" if recipient else "place_of_performance",
    )


async def _read(series_id: str, wanted: Wanted) -> tuple[ReadSeries, list[Provenance]]:
    field, (agency, state, country, location) = read_id(series_id)
    kinds = {parts(period).kind for period in wanted.periods}
    first = max(FIRST_YEAR, first_year(wanted, client.today().year))
    asked: list[tuple[Frequency, int]] = [("fiscal_year", FIRST_YEAR)]
    asked += [("month", first)] if "M" in kinds else []
    asked += [("quarter", first)] if "Q" in kinds else []

    # Defense contracts arrive late, so their newest months still grow.
    late = field in DEFENSE_AWARDS and (
        agency is None or places.agency(agency).code in DEFENSE
    )
    settled = client.today() - timedelta(days=DEFENSE_LAG_DAYS)
    observations, provenance = {}, []
    for frequency, start in asked:
        result = await client.get_spending(
            agency, state, country, location, frequency, start, None
        )
        provenance.append(result.provenance)
        for row in result.rows:
            period = _period(row.period)
            year, month, _ = period_end(period)
            observations[period] = ReadObservation(
                getattr(row, field),
                preliminary=late and date(year, month, 28) > settled,
                partial=None
                if row.complete
                else f"the days up to {client.today().isoformat()}",
            )
    place: str | None = NATION
    partners: tuple[str, ...] = ()
    if country:
        partners = (places.country(country).name, country)
        # A question about the country of Georgia does not name the state.
        place = None if states(partners[0]) else NATION
    elif state:
        place = places.state(state).name
    series = ReadSeries(
        observations, units=client.UNITS, place=place, partners=partners
    )
    return series, provenance


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
