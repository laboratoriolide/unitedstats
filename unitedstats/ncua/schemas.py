from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class TotalsRow(BaseModel):
    place: str
    quarter: str = Field(description="'2026-Q3'. Amounts are at the end of it.")
    credit_unions: int = Field(description="Federally insured credit unions.")
    federal: int = Field(description="Of these, with a federal charter.")
    state_chartered: int = Field(description="Of these, with a state charter.")
    members: int = Field(description="Someone in two credit unions counts twice.")
    assets: int = Field(description="Dollars.")
    shares_and_deposits: int = Field(
        description="Dollars. What members have saved: credit unions call it shares."
    )
    loans: int = Field(description="Dollars.")
    net_income_year_to_date: int = Field(
        description="Dollars, from January 1 to the end of the quarter."
    )
    net_income_annual_rate: int = Field(
        description="Dollars: the same at an annual rate, as NCUA's summaries give it."
    )


class TotalsResult(BaseModel):
    rows: list[TotalsRow] = Field(
        description="Newest first; within a quarter, the place with most assets first."
    )
    citation: str
    warnings: list[str]
    provenance: Provenance


class CreditUnionRow(BaseModel):
    charter: int = Field(description="NCUA's charter number.")
    name: str = Field(
        description="As NCUA has it, often without 'Federal Credit Union'."
    )
    other_names: list[str] = Field(description="Trade names it reports to NCUA.")
    city: str
    state: str = Field(description="The state whose totals include it.")
    kind: str = Field(description="Its charter, and whether it has federal insurance.")
    members: int | None
    assets: int | None = Field(description="Dollars.")
    shares_and_deposits: int | None = Field(description="Dollars.")
    loans: int | None = Field(description="Dollars.")
    net_income_year_to_date: int | None = Field(description="Dollars since January 1.")


class SearchResult(BaseModel):
    quarter: str
    total: int = Field(description="Credit unions that match, listed here or not.")
    credit_unions: list[CreditUnionRow] = Field(description="The largest first.")
    citation: str
    warnings: list[str]
    provenance: Provenance
