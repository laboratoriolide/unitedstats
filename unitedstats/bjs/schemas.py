from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance

Difference = Literal[
    "significant at 95 percent", "significant at 90 percent", "not significant"
]


class Estimate(BaseModel):
    year: int
    value: float | None = Field(description="Null if BJS gives no estimate.")
    unit: str
    standard_error: float | None = Field(description="As BJS publishes it.")
    margin_of_error: float | None = Field(
        description="Plus or minus, at the 95 percent level: 1.96 standard errors."
    )
    change_since: Difference | None = Field(
        description="BJS's own test of the difference between this year and the "
        "comparison year. Null for the comparison year itself, or without an estimate."
    )
    use_with_caution: bool = Field(
        default=False,
        description="BJS marks it as based on 10 or fewer sample cases, or as having a "
        "coefficient of variation over 50 percent.",
    )


class CrimeRow(Estimate):
    crime: str


class GroupRow(CrimeRow):
    group: str


class TrendRow(Estimate):
    counted: Literal["all", "reported to police"]


class VictimizationResult(BaseModel):
    report: str = Field(description="The BJS report the figures are from.")
    preliminary: bool
    comparison_year: int = Field(description="The year BJS tests the others against.")
    rows: list[CrimeRow] = Field(description="By crime, the newest year first.")
    citation: str
    warnings: list[str]
    provenance: Provenance


class GroupResult(BaseModel):
    report: str = Field(description="The BJS report the figures are from.")
    comparison_year: int = Field(description="The year BJS tests the other against.")
    rows: list[GroupRow] = Field(description="By crime and group, newest year first.")
    citation: str
    warnings: list[str]
    provenance: Provenance


class TrendResult(BaseModel):
    report: str = Field(description="The BJS report the figures are from.")
    comparison_year: int = Field(description="The year BJS tests the others against.")
    rows: list[TrendRow] = Field(description="The newest year first.")
    citation: str
    warnings: list[str]
    provenance: Provenance
