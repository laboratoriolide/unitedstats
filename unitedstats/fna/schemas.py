from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class SnapRow(BaseModel):
    place: str
    period: str = Field(description="A month, '2026-09', or a fiscal year, 'FY2026'.")
    persons: int | None = Field(
        description="People in SNAP that month. For a year, the average of its months."
    )
    households: int | None = Field(description="Counted in the same way.")
    benefits: int | None = Field(
        description="Dollars of benefits in the whole month or year."
    )
    benefit_per_person: float | None = Field(
        description="Dollars per month, also for a year."
    )
    benefit_per_household: float | None = Field(description="Dollars per month.")
    months: int = Field(description="Months covered: under 12 if a year is not over.")


class SnapResult(BaseModel):
    rows: list[SnapRow] = Field(
        description="Newest first; within a period, the place with most people first."
    )
    data_as_of: str | None = Field(description="Date of the newest data used.")
    citation: str
    warnings: list[str]
    provenance: Provenance


class SnapCostRow(BaseModel):
    period: str = Field(description="Fiscal year, such as 'FY2025'.")
    persons_thousands: float = Field(description="Average of the months.")
    benefit_per_person: float = Field(description="Dollars per month.")
    benefits: float = Field(description="Millions of dollars.")
    other_costs: float = Field(
        description="Millions of dollars: the federal share of state administration, "
        "nutrition education, employment and training, and other federal costs."
    )
    total_costs: float = Field(description="Benefits and other costs, in millions.")


class SnapCostResult(BaseModel):
    rows: list[SnapCostRow] = Field(description="Newest first.")
    data_as_of: str | None
    citation: str
    warnings: list[str]
    provenance: Provenance
