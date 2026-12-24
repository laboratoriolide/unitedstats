from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance

Dataset = Literal["1-year", "5-year"]


class TradeObservation(BaseModel):
    period: str = Field(description="'2025' or '2025-10'.")
    exports: float = Field(description="U.S. exports to the partner.")
    imports: float = Field(description="U.S. imports from the partner.")
    balance: float = Field(
        description="Exports minus imports, computed here. Negative is a U.S. deficit."
    )
    months: str | None = Field(
        default=None, description="Set when the year is incomplete: what it covers."
    )


class PartnerTrade(BaseModel):
    code: str = Field(description="Census country code.")
    name: str
    observations: list[TradeObservation] = Field(description="Newest first.")
    citation: str


class TradeResult(BaseModel):
    units: str
    partners: list[PartnerTrade]
    warnings: list[str]
    provenance: Provenance


class AcsLine(BaseModel):
    variable: str = Field(description="Pass this to census_get_acs.")
    label: str = Field(description="The line, with the headings above it.")
    title: str = Field(description="Title of the table.")
    universe: str = Field(description="Who or what the table counts.")


class AcsSearchResult(BaseModel):
    dataset: Dataset
    year: int
    matches: list[AcsLine]
    total_matches: int
    provenance: Provenance


class AcsObservation(BaseModel):
    variable: str
    geography: str
    geo_id: str
    period: str = Field(description="'2025', or '2020-2024' for 5-year estimates.")
    estimate: float | None
    margin_of_error: float | None = Field(
        description="At the 90 percent confidence level."
    )
    note: str | None = Field(
        default=None, description="Why a value is missing or needs care."
    )


class AcsResult(BaseModel):
    dataset: Dataset
    variables: list[AcsLine]
    observations: list[AcsObservation] = Field(description="Newest first.")
    citations: list[str]
    warnings: list[str]
    provenance: list[Provenance] = Field(description="One for each data file.")


class ReportRow(BaseModel):
    section: str | None = Field(description="The heading the row sits under.")
    label: str
    values: list[float | None] = Field(description="In the order of `columns`.")
    significant: list[str] = Field(
        description="Columns where Census prints an asterisk: the change is "
        "statistically different from zero at the 90 percent level."
    )
    footnotes: list[str] = Field(description="Markers explained in `notes`.")


class ReportTable(BaseModel):
    table: int
    title: str
    basis: str = Field(description="The dollars used and other conditions.")
    columns: list[str]
    rows: list[ReportRow]
    total_rows: int = Field(description="Rows that matched, before any cut.")
    notes: list[str]
    warnings: list[str]
    citation: str
    provenance: Provenance
