from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance

PERIOD = (
    "'2026-11' for a month, 'FY2026' for a fiscal year (October to September; until "
    "FY1976 it ended on June 30)."
)


class _Result(BaseModel):
    units: str
    citation: str
    warnings: list[str]
    provenance: Provenance


class DebtRow(BaseModel):
    period: str = Field(description=f"'2026-11-30' for a day. {PERIOD}")
    date: str = Field(description="The day the debt was measured.")
    total: float = Field(description="Total public debt outstanding.")
    held_by_public: float | None = Field(
        description="Null where Treasury publishes only the total."
    )
    intragovernmental: float | None = Field(
        description="Owed to federal trust funds and accounts."
    )


class DebtResult(_Result):
    rows: list[DebtRow] = Field(description="Newest first.")


class BudgetRow(BaseModel):
    period: str = Field(description=PERIOD)
    receipts: float
    outlays: float
    deficit: float = Field(
        description="Outlays minus receipts. A negative number is a surplus."
    )
    months: int = Field(
        description="Months covered. A fiscal year with fewer than 12 is not over."
    )
    statement: str = Field(
        description="The monthly statement the figure comes from: the newest one that "
        "prints it."
    )


class BudgetResult(_Result):
    rows: list[BudgetRow] = Field(description="Newest first.")


class BreakdownRow(BaseModel):
    month: str
    side: str = Field(description="'receipts' or 'outlays'.")
    category: str = Field(
        description="A source of receipts or a function of outlays. 'Total' is the sum "
        "of the rest of its side."
    )
    month_amount: float | None
    fiscal_year_to_date: float | None = Field(
        description="From October to this month. In a September row, the full year."
    )
    prior_year_to_date: float | None = Field(
        description="The same months one fiscal year earlier."
    )


class BreakdownResult(_Result):
    rows: list[BreakdownRow]


class RateRow(BaseModel):
    month: str
    security_type: str
    security: str
    rate: float | None


class RateResult(_Result):
    rows: list[RateRow] = Field(description="Newest month first.")


class InterestRow(BaseModel):
    period: str = Field(description=PERIOD)
    total: float
    public_issues: float = Field(
        description="On bills, notes, bonds and savings bonds."
    )
    government_accounts: float = Field(
        description="On securities held by federal trust funds and accounts."
    )
    months: int = Field(
        description="Months covered. A fiscal year with fewer than 12 is not over."
    )


class InterestResult(_Result):
    rows: list[InterestRow] = Field(description="Newest first.")
