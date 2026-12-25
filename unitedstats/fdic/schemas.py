from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class _Result(BaseModel):
    units: str
    citation: str
    warnings: list[str]
    provenance: Provenance


class Bank(BaseModel):
    cert: int = Field(
        description="FDIC certificate number, which the other tools take."
    )
    name: str
    city: str | None
    state: str | None = Field(description="Where the bank has its head office.")
    open: bool = Field(description="False if it closed, failed or merged.")
    closed: str | None = Field(description="The day it stopped being a separate bank.")
    established: str | None
    holding_company: str | None
    regulator: str | None = Field(description="Its main federal supervisor.")
    report_date: str | None = Field(description="The date of the figures below.")
    assets: float | None
    deposits: float | None
    offices: int | None = Field(description="Offices in the United States.")


class BanksResult(_Result):
    total: int = Field(description="Banks that match, of which `banks` has the first.")
    banks: list[Bank] = Field(
        description="Banks whose name has all the words first, then the largest first."
    )


class FinancialsRow(BaseModel):
    cert: int
    name: str
    quarter: str = Field(description="Such as '2026-Q3'.")
    assets: float | None
    deposits: float | None
    domestic_deposits: float | None
    uninsured_deposits: float | None = Field(
        description="The bank's own estimate, for its domestic offices. Null if it "
        "reports none."
    )
    net_loans: float | None = Field(description="Loans and leases, after allowances.")
    equity: float | None
    net_income: float | None = Field(description="In this quarter alone.")
    net_income_year_to_date: float | None = Field(
        description="From January. In a Q4 row, the full year."
    )
    return_on_assets: float | None = Field(
        description="Percent, for the quarter at an annual rate."
    )
    return_on_equity: float | None = Field(
        description="Percent, for the quarter at an annual rate."
    )
    net_interest_margin: float | None = Field(
        description="Percent, for the quarter at an annual rate."
    )
    noncurrent_loan_rate: float | None = Field(
        description="Percent of loans 90 days past due or no longer accruing interest."
    )
    net_charge_off_rate: float | None = Field(
        description="Percent of loans written off, for the quarter at an annual rate."
    )
    cet1_ratio: float | None = Field(
        description="Common equity tier 1 capital, percent of risk-weighted assets."
    )
    offices: int | None = Field(description="Offices in the United States.")
    employees: int | None = Field(description="Full-time equivalent.")


class FinancialsResult(_Result):
    rows: list[FinancialsRow] = Field(description="By bank, newest quarter first.")


class IndustryRow(BaseModel):
    period: str = Field(description="'2026-Q3' for a quarter, '2025' for a year.")
    institutions: int
    branches: int | None = Field(
        description="Without head offices. Only in yearly rows."
    )
    assets: float | None
    deposits: float | None
    domestic_deposits: float | None = Field(description="Only in quarterly rows.")
    net_loans: float | None = Field(description="Loans and leases, after allowances.")
    equity: float | None
    net_income: float | None = Field(description="In this quarter, or this year.")
    net_income_year_to_date: float | None = Field(
        description="From January. In a Q4 row, the full year. Only in quarterly rows."
    )


class IndustryResult(_Result):
    coverage: str = Field(description="Which institutions the rows add up.")
    rows: list[IndustryRow] = Field(description="Newest first.")


class FailureYear(BaseModel):
    year: int
    count: int
    assets: float | None = Field(description="Null where FDIC lacks a bank's figure.")
    deposits: float | None = Field(description="Null where FDIC lacks a bank's figure.")
    estimated_loss: float | None = Field(
        description="Null where FDIC has no complete estimate."
    )


class Failure(BaseModel):
    name: str
    cert: int | None
    city: str | None
    state: str | None
    date: str
    kind: str = Field(description="'failure', or 'assistance' if it stayed open.")
    resolution: str | None
    acquirer: str | None
    assets: float | None = Field(description="In its last report before the failure.")
    deposits: float | None = Field(description="In its last report before the failure.")
    estimated_loss: float | None = Field(
        description="Loss to the insurance fund. Null if FDIC gives no estimate."
    )
    loss_as_of: str | None


class FailuresResult(_Result):
    total: int = Field(description="Banks in the period, of which `banks` has some.")
    years: list[FailureYear] = Field(
        description="Newest first, with the years that had none."
    )
    banks: list[Failure] = Field(description="Newest first.")


class LocalBank(BaseModel):
    cert: int
    name: str
    branches: int = Field(description="Offices in the area, the head office included.")
    deposits: float = Field(description="Held in those offices.")
    share: float | None = Field(description="Percent of the area's deposits.")


class LocalDepositsResult(_Result):
    area: str
    date: str = Field(description="The day deposits were counted, always a June 30.")
    institutions: int
    branches: int
    deposits: float
    banks: list[LocalBank] = Field(description="Largest share first.")
