from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance

VALUES = (
    "By level. d1_or_worse is the part in drought: D1, D2, D3 and D4 together. "
    "d0_or_worse adds land that is dry but not in drought. The levels overlap, so never "
    "add them up. d1_only is moderate drought alone."
)


class DroughtWeek(BaseModel):
    map_date: str = Field(
        description="The Tuesday the map describes. It holds for seven days and comes "
        "out that Thursday."
    )
    values: dict[str, float] = Field(description=VALUES)


class PlaceDrought(BaseModel):
    place_id: str = Field(description="US, CONUS, a state's letters or a FIPS code.")
    name: str
    weeks: list[DroughtWeek] = Field(
        description="Newest first. By year, the week of each year with most drought."
    )


class DroughtResult(BaseModel):
    measure: str
    units: str
    levels: dict[str, str]
    places: list[PlaceDrought]
    warnings: list[str]
    citation: str = Field(description="Give it with the figures: the authors ask so.")
    provenance: list[Provenance]


class RankedPlace(BaseModel):
    rank: int = Field(description="Places with the same share have the same rank.")
    place_id: str
    name: str
    values: dict[str, float] = Field(description=VALUES)


class DroughtRanking(BaseModel):
    map_date: str = Field(description="The Tuesday the map describes.")
    ranked_by: str
    units: str
    levels: dict[str, str]
    places_ranked: int
    places_with_any: int = Field(
        description="Places with some of their area at this level or worse."
    )
    places_covered: int = Field(description="Places with all of it.")
    rows: list[RankedPlace]
    warnings: list[str]
    citation: str = Field(description="Give it with the figures: the authors ask so.")
    provenance: list[Provenance]
