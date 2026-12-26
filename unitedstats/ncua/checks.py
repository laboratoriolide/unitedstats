"""Reads credit union figures again for check_answer."""

from unitedstats.answer_check.periods import parts
from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamUnavailable
from unitedstats.core.models import Provenance
from unitedstats.ncua import files, units
from unitedstats.ncua.constants import MAX_QUARTERS

FORM = "'assets/Texas', 'members/United States' or 'assets/5536' (charter number)"
UNITS = {
    "credit_unions": "Credit unions",
    "federal": "Credit unions",
    "state_chartered": "Credit unions",
    "members": "Members",
    "assets": "U.S. dollars",
    "shares_and_deposits": "U.S. dollars",
    "loans": "U.S. dollars",
    "net_income_year_to_date": "U.S. dollars",
    "net_income_annual_rate": "U.S. dollars at an annual rate",
}


def _quarters(wanted: Wanted, known: list[str]) -> set[str]:
    """The newest, the ones cited, and those they are compared with."""
    found = {max(known)}
    for year, kind, number in map(parts, wanted.periods):
        if kind in "AQ":
            quarter = 4 if kind == "A" else number
            before = f"{year}-Q{quarter - 1}" if quarter > 1 else f"{year - 1}-Q4"
            compared = {f"{year - 1}-Q{quarter}", before} if wanted.changes else set()
            found |= {f"{year}-Q{quarter}"} | compared
    return found & set(known)


def _value(measure: str, place: str, quarter: files.Quarter) -> int | None:
    if place.isdecimal():
        rows = [one for one in quarter.credit_unions if one.charter == int(place)]
        return getattr(rows[0], measure, None) if rows else None
    return getattr(units.total(place, quarter), measure, None)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    # Each quarter is a large file, so the limit is for all the series together.
    used: set[str] = set()

    async def read_one(
        series_id: str, periods: Wanted
    ) -> tuple[ReadSeries, list[Provenance]]:
        name, place = split_id(series_id, 2, FORM)
        measure = pick(name, UNITS, "credit union figure")
        if not place.isdecimal():
            names = units.resolve_places([place])
            if len(names) > 1:
                raise InvalidInput(f"Give one place, not {place!r}.")
            place = names[0]
        quarters = _quarters(periods, list(await files.links()))
        if len(used | quarters) > MAX_QUARTERS:
            raise UpstreamUnavailable(
                f"One check reads at most {MAX_QUARTERS} quarters of NCUA's files. "
                "Check this figure in another call."
            )
        used.update(quarters)
        read = await files.load(sorted(quarters))
        found = {quarter.quarter: _value(measure, place, quarter) for quarter in read}
        observations = {
            q: ReadObservation(v) for q, v in found.items() if v is not None
        }
        if not observations:
            raise NotFound(
                f"There is no {measure!r} for {place} in {', '.join(found)}."
            )
        # A fourth quarter has the amounts of December 31 and the income of the year.
        observations |= {q[:4]: v for q, v in observations.items() if q.endswith("Q4")}
        to_date = measure == "net_income_year_to_date"
        series = ReadSeries(
            observations,
            units=UNITS[measure],
            place=None if place.isdecimal() else place,
            note=units.NET_INCOME if to_date else units.AS_PUBLISHED,
        )
        return series, [files.provenance(read)]

    return await read_each(wanted, read_one)
