"""The master file. FHFA replaces it every month and revises the whole history."""

from unitedstats.archive.model import ArchivedFile, Reading
from unitedstats.fhfa import constants
from unitedstats.fhfa.client import parse


def _read(content: bytes, series_id: str) -> Reading | None:
    parts = series_id.strip().split("/")
    if len(parts) != 4 or parts[3].lower() not in ("sa", "nsa"):
        return None
    index, frequency, place_id, adjustment = parts
    places = parse(content).get((index.lower(), frequency.lower()), {})
    series = places.get(place_id.upper())
    adjusted = adjustment.lower() == "sa"
    values = series.index(adjusted) if series else {}
    if not series or not values:
        return None
    return Reading(
        title=(
            f"FHFA House Price Index, {index.lower()}, {series.name}, "
            f"{'' if adjusted else 'not '}seasonally adjusted"
        ),
        units="Index",
        values=dict(values),
    )


ARCHIVED = (
    ArchivedFile(
        file_id="fhfa-hpi-master",
        agency="Federal Housing Finance Agency",
        title="FHFA House Price Index for the US, states and metros",
        url=constants.FILE,
        read=_read,
        example_series="purchase-only/monthly/USA/sa",
        series_help=(
            "index/frequency/place_id/sa or nsa, such as purchase-only/quarterly/TX/sa. "
            "fhfa_search_places gives the place_id and the indexes of each place."
        ),
        notice=constants.NOTICE,
    ),
)
