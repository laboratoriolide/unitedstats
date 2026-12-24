from pydantic import BaseModel, Field


class DifferenceTest(BaseModel):
    difference: float = Field(description="Second estimate minus the first.")
    margin_of_error: float = Field(
        description="Of the difference, at `confidence_level`."
    )
    percent_change: float | None = Field(
        description="Difference over the first estimate. Null if that is zero."
    )
    z_score: float
    confidence_level: int
    significant: bool
    conclusion: str
    formula: str
    notes: list[str]
    method: str
