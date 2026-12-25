from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class _Figures(BaseModel):
    units: str
    provisional: bool = Field(
        description="True if CDC may still revise the figures. Say so when citing them."
    )
    citation: str
    warnings: list[str]


class _Result(_Figures):
    provenance: Provenance


class RateRow(BaseModel):
    month: str = Field(description="The month, or the last of the 12 months covered.")
    topic: str = Field(description="'Overall' for deaths.")
    indicator: str = Field(description="A cause of death, an age group or a type.")
    race: str
    rate: float | None
    unit: str
    flag: str | None = Field(description="CDC's reason for a missing rate.")


class RateResult(_Result):
    rows: list[RateRow] = Field(description="Newest month first.")


class CountRow(BaseModel):
    month: str = Field(description="The month, or the last of the 12 months covered.")
    state: str
    count: int | None


class CountResult(_Result):
    rows: list[CountRow] = Field(description="Newest month first.")


class DeathsRow(BaseModel):
    period: str = Field(description="'2026-11' for a month, '2026' for a year.")
    state: str
    through: str = Field(
        description="Last day counted. Before the end of the period, it is not over."
    )
    deaths: int | None = Field(description="From all causes.")
    covid_19: int | None = Field(description="Null if from 1 to 9.")
    pneumonia: int | None = Field(description="Null if from 1 to 9.")
    influenza: int | None = Field(description="Null if from 1 to 9.")


class DeathsResult(_Result):
    rows: list[DeathsRow] = Field(description="Newest period first.")


class StateRateRow(BaseModel):
    quarter: str = Field(description="The quarter, or the last of the four covered.")
    state: str
    cause: str
    rate: float | None


class StateRateResult(_Result):
    rows: list[StateRateRow] = Field(description="Newest quarter first.")


class LeadingRow(BaseModel):
    year: str
    state: str
    cause: str
    deaths: int | None
    age_adjusted_rate: float | None = Field(description="Deaths per 100,000 people.")


class LeadingResult(_Result):
    rows: list[LeadingRow] = Field(
        description="Newest year first, and the causes with most deaths first."
    )


class LifeRow(BaseModel):
    year: str
    state: str = Field(description="A state, or 'United States'.")
    sex: str
    life_expectancy: float | None = Field(description="At birth, in years.")
    standard_error: float | None = Field(description="CDC gives none for the nation.")


class LifeResult(_Figures):
    rows: list[LifeRow] = Field(
        description="Newest year first. Within a year and sex, the highest first."
    )
    provenance: list[Provenance] = Field(description="One for each dataset or report.")
