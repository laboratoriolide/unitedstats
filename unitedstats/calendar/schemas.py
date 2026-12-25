from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class Release(BaseModel):
    title: str
    agency: str
    date: str = Field(description="'2027-01-13'.")
    time: str | None = Field(description="Eastern Time, 24 hours. None if not given.")
    period: str | None = Field(
        description="What the data are for. None if it is in the title, or for a "
        "decision."
    )
    source: str = Field(description="The agency's own calendar.")


class CalendarResult(BaseModel):
    today: str = Field(description="Today's date in Eastern Time.")
    from_date: str
    to_date: str
    releases: list[Release] = Field(description="Soonest first.")
    left_out: int = Field(description="Later releases that matched and are not here.")
    citation: str
    warnings: list[str]
    provenance: Provenance
