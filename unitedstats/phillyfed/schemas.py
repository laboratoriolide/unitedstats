from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class PublishedJobs(BaseModel):
    release: str = Field(
        description="Month in which BLS published it: '2026-11' is the jobs report that "
        "came out in November 2026."
    )
    release_number: int = Field(
        description="1 is the first report with this month, 2 the next one."
    )
    change: int | None = Field(
        description="Jobs added in the month, in thousands, as that report gave it."
    )
    level: int = Field(description="Number of jobs, in thousands, in that report.")


class MonthJobs(BaseModel):
    month: str = Field(description="The month the jobs were added in.")
    versions: list[PublishedJobs] = Field(description="Oldest first.")
    revision: int | None = Field(
        description="Last change in `versions` less the first one, in thousands. Null "
        "with a single version."
    )


class RevisionsResult(BaseModel):
    title: str
    units: str
    seasonally_adjusted: bool
    newest_release: str = Field(
        description="The last report in the file. BLS may have published a newer one."
    )
    months: list[MonthJobs] = Field(description="Oldest first.")
    citation: str
    warnings: list[str]
    provenance: Provenance


class PublishedGrowth(BaseModel):
    vintage: str = Field(
        description="'2026-11' is what stood in the middle of November 2026, before "
        "BEA's release at the end of that month."
    )
    estimate: Literal["first", "second", "third"] | None = Field(
        description="BEA calls them the advance, second and third estimates; before "
        "2009, advance, preliminary and final. Null for later versions, and for a "
        "quarter that BEA published late."
    )
    growth: float | None = Field(
        description="Percent change from the quarter before, at an annual rate, from "
        "both quarters of the same vintage."
    )
    level: float = Field(
        description="Billions of dollars at an annual rate, in the prices of the base "
        "year BEA used then. Do not compare levels of two vintages."
    )


class QuarterGrowth(BaseModel):
    quarter: str
    versions: list[PublishedGrowth] = Field(description="Oldest first.")
    revision: float | None = Field(
        description="Last growth in `versions` less the first one, in percentage "
        "points. Null with a single version."
    )


class GrowthResult(BaseModel):
    title: str
    units: str
    seasonally_adjusted: bool
    newest_vintage: str = Field(
        description="The last month in the file. BEA may have published since."
    )
    quarters: list[QuarterGrowth] = Field(description="Oldest first.")
    citation: str
    warnings: list[str]
    provenance: Provenance
