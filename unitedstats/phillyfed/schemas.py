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
