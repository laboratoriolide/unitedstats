from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance
from unitedstats.dhs.constants import Border, Measure


class YearValue(BaseModel):
    fiscal_year: int
    persons: int | None = Field(description="Null if DHS prints no number.")


class CountryYears(BaseModel):
    country: str = Field(description="As DHS prints it. Can be a region or Total.")
    values: list[YearValue] = Field(description="Newest first.")


class YearbookResult(BaseModel):
    measure: Measure
    title: str
    countries: list[CountryYears]
    note: str
    citation: str
    provenance: Provenance


class CountryClasses(BaseModel):
    country: str = Field(description="As DHS prints it. Can be a region or Total.")
    persons: dict[str, int | None] = Field(
        description="Persons by class of admission. Null if DHS prints no number."
    )


class ClassResult(BaseModel):
    fiscal_year: int
    title: str
    countries: list[CountryClasses]
    note: str
    citation: str
    provenance: Provenance


class EncounterCount(BaseModel):
    period: str = Field(description="'FY2026', or '2026-11' for a calendar month.")
    encounters: int
    apprehensions: int = Field(
        description="By the Border Patrol, between ports of entry."
    )
    inadmissibles: int = Field(description="At ports of entry.")
    expulsions: int = Field(description="Under Title 42, which ended in May 2023.")
    months: str | None = Field(
        default=None, description="Months covered, if the fiscal year is incomplete."
    )
    same_months_year_earlier: int | None = Field(
        default=None,
        description="Encounters in the same months of the fiscal year before. Only "
        "for an incomplete year.",
    )


class CitizenshipEncounters(BaseModel):
    citizenship: str = Field(description="As CBP prints it, or Total.")
    observations: list[EncounterCount] = Field(description="Newest first.")


class EncountersResult(BaseModel):
    border: Border
    latest_month: str
    citizenships: list[CitizenshipEncounters]
    note: str
    files: list[str] = Field(description="The CBP files read.")
    citation: str
    provenance: Provenance
