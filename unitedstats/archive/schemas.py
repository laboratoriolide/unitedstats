from datetime import datetime

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class Copy(BaseModel):
    """One line of the archive's index: a copy, and how long the file stayed so."""

    file_id: str
    source_url: str
    blob: str = Field(description="Where the gzipped copy is, inside the archive.")
    sha256: str = Field(description="Of the file as downloaded, before gzip.")
    size: int
    retrieved_at: datetime
    last_seen_at: datetime = Field(description="Last check that found it unchanged.")
    last_modified: datetime | None = Field(description="As the publisher reports it.")


class Index(BaseModel):
    copies: list[Copy] = Field(default_factory=list, description="Oldest first.")


class ArchivedFileInfo(BaseModel):
    file_id: str
    agency: str
    title: str
    series_help: str
    example_series: str
    copies: int
    earliest_date: datetime | None = Field(
        description="us_get_vintage cannot answer for dates before this one. Null "
        "until the first copy is kept."
    )
    last_checked_at: datetime | None


class ArchiveList(BaseModel):
    files: list[ArchivedFileInfo]


class PublishedValue(BaseModel):
    period: str
    value: float | None = Field(description="Null where the agency gave no number.")
    preliminary: bool
    published_by: datetime = Field(
        description="The value was public by this moment. It may have come out earlier."
    )
    last_seen_at: datetime = Field(
        description="Last check at which this was still the published value."
    )
    copy_url: str = Field(description="The kept copy, gzipped.")
    copy_sha256: str = Field(description="Checksum of the copy once unzipped.")


class VintageResult(BaseModel):
    file_id: str
    series_id: str
    title: str
    units: str | None
    as_of: str | None = Field(description="Null when every kept value was asked for.")
    values: list[PublishedValue] = Field(
        description="By period, then oldest first. Without as_of, a period has one "
        "entry for each time its value changed."
    )
    citation: str
    warnings: list[str]
    provenance: Provenance
