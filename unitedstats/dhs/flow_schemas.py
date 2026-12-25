from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class FlowPeriod(BaseModel):
    period: str = Field(description="'FY2024', or '2024-11' for a calendar month.")
    counts: dict[str, int | None] = Field(
        description="By kind; `definitions` says what each one is. Null if DHS prints "
        "no number for this nationality or period. Null is not zero."
    )
    preliminary: bool = Field(
        description="True for figures of the key metrics, which DHS may revise."
    )
    months: str | None = Field(
        default=None, description="Months covered, if the fiscal year is incomplete."
    )


class NationalityFlow(BaseModel):
    nationality: str = Field(description="As DHS prints it. Can be a region or Total.")
    periods: list[FlowPeriod] = Field(description="Newest first.")


class FlowResult(BaseModel):
    title: str
    definitions: dict[str, str] = Field(
        description="What DHS counts under each kind. Say it with the figure."
    )
    nationalities: list[NationalityFlow]
    warnings: list[str]
    files: list[str] = Field(description="The DHS pages and files read.")
    citation: str
    provenance: Provenance
