from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class HomeLoansRow(BaseModel):
    place: str
    year: int = Field(description="The year of the decision on the application.")
    group: str | None = Field(
        description="The loan purpose, loan type, race, ethnicity or sex, if asked for."
    )
    applications: int = Field(
        description="All of them: the sum of the five outcomes in this row."
    )
    originated: int = Field(description="Loans made.")
    originated_amount: float = Field(description="Of the loans made.")
    approved_not_accepted: int = Field(
        description="The lender said yes and the applicant did not take the loan."
    )
    denied: int
    withdrawn: int = Field(description="By the applicant, before a decision.")
    incomplete: int = Field(description="Closed because papers were missing.")
    denial_rate: float | None = Field(
        description="Percent: denied / (originated + approved_not_accepted + denied). "
        "Null if the lenders decided on none."
    )


class HomeLoansResult(BaseModel):
    rows: list[HomeLoansRow] = Field(
        description="By place in the order asked for, newest year first."
    )
    units: str
    citation: str
    warnings: list[str]
    provenance: Provenance
