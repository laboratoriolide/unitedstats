from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class _Result(BaseModel):
    scope: str = Field(description="Which awards the figures cover.")
    units: str
    citation: str
    warnings: list[str]
    provenance: Provenance


class SpendingRow(BaseModel):
    period: str = Field(
        description="'FY2025' (October 2024 to September 2025), 'FY2025 Q1' (October to "
        "December 2024) or the calendar month '2024-10'."
    )
    complete: bool = Field(description="False if the period is not over.")
    total: float = Field(description="Sum of the award types that follow.")
    contracts: float
    contract_vehicles: float = Field(
        description="Money put directly on indefinite delivery vehicles, the framework "
        "agreements that later orders draw on."
    )
    grants: float = Field(description="Grants and cooperative agreements.")
    direct_payments: float = Field(
        description="Payments such as Social Security and Medicare benefits."
    )
    loans: float = Field(
        description="What the loans are expected to cost the government, not the amount "
        "lent."
    )
    other: float = Field(description="Insurance and other assistance.")


class SpendingResult(_Result):
    rows: list[SpendingRow] = Field(description="Newest first.")


class RankRow(BaseModel):
    rank: int
    name: str
    code: str
    amount: float


class RankResult(_Result):
    fiscal_year: int
    total: float = Field(
        description="Sum of every agency or place, also those that `limit` leaves out."
    )
    count: int = Field(description="How many agencies or places have awards.")
    rows: list[RankRow] = Field(description="Largest first.")
