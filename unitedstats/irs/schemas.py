from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance
from unitedstats.irs.constants import ItemName

IncomeRank = Literal[
    "amount", "average", "percent_of_agi", "all_returns", "individuals"
]
MigrationRank = Literal[
    "net_people", "net_returns", "net_agi", "people_in", "people_out"
]


class IncomeRow(BaseModel):
    state: str = Field(description="Postal code. US is the total, OA other areas.")
    name: str
    year: int = Field(description="Tax year: when the income was earned.")
    income_class: str = Field(description="Size of adjusted gross income.")
    all_returns: int = Field(description="Every return filed, rounded to 10.")
    individuals: int = Field(description="Filers, spouses and dependents on them.")
    item: ItemName
    returns_with_item: int
    amount: int = Field(description="Thousands of current dollars.")
    average: float | None = Field(
        description="Dollars per return that has the item. Computed. A mean."
    )
    percent_of_agi: float | None = Field(
        description="Amount as a percent of adjusted gross income. Computed. For "
        "income_tax, the average tax rate."
    )


class IncomeResult(BaseModel):
    rows: list[IncomeRow]
    total_states: int = Field(description="How many there were before the cut.")
    items: dict[str, str] = Field(description="What each item is.")
    note: str
    warnings: list[str]
    citations: list[str]
    provenance: list[Provenance]


class Flow(BaseModel):
    returns: int = Field(description="Tax returns, close to households.")
    people: int = Field(description="Filers, spouses and dependents on them.")
    agi: int = Field(
        description="Adjusted gross income, in thousands of current dollars, from "
        "the return filed after the move."
    )


class StateMigration(BaseModel):
    state: str
    name: str
    period: str = Field(description="Filing years compared, such as 2023-2024.")
    arrived: Flow = Field(description="From other states.")
    left: Flow = Field(description="To other states.")
    net: Flow = Field(description="Arrived minus left. Negative is a loss.")
    arrived_from_abroad: Flow | None
    left_abroad: Flow | None
    moved_within_state: Flow | None = Field(
        description="To another county of the same state. Not published before "
        "2013-2014."
    )
    stayed: Flow = Field(description="Same county in both years.")


class StateMigrationResult(BaseModel):
    rows: list[StateMigration]
    total_states: int = Field(description="How many there were before the cut.")
    note: str
    warnings: list[str]
    citations: list[str]
    provenance: list[Provenance]


class StateFlow(BaseModel):
    other_state: str
    name: str
    period: str = Field(description="Filing years compared, such as 2023-2024.")
    arrived: Flow | None = Field(
        description="From the other state. Null where the IRS withholds it."
    )
    left: Flow | None = Field(
        description="To the other state. Null where the IRS withholds it."
    )
    net: Flow | None = Field(description="Arrived minus left. Negative is a loss.")


class FlowsResult(BaseModel):
    state: str
    name: str
    rows: list[StateFlow]
    total_states: int = Field(description="How many there were before the cut.")
    note: str
    warnings: list[str]
    citations: list[str]
    provenance: list[Provenance]
