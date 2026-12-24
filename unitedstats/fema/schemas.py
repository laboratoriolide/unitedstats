from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class _Result(BaseModel):
    units: str
    citation: str
    warnings: list[str]
    provenance: Provenance


class Aid(BaseModel):
    people_approved: int | None = Field(
        description="Applications approved for Individual Assistance."
    )
    individual_assistance: float | None = Field(
        description="Approved for people under the Individuals and Households Program."
    )
    public_assistance: float | None = Field(
        description="Obligated to governments and nonprofits, for debris removal, "
        "emergency work and repairs."
    )
    hazard_mitigation: float | None = Field(
        description="Obligated to reduce the damage of future disasters."
    )
    total_assistance: float | None = Field(
        description="Sum of the three amounts. Null where FEMA gives none of them."
    )


class TotalsRow(Aid):
    year: int | None = Field(description="Year of the declaration. Null if not asked.")
    state: str | None = Field(description="Null if not asked.")
    incident_type: str | None = Field(description="Null if not asked.")
    declarations: int
    major_disasters: int
    emergencies: int
    fires: int


class TotalsResult(_Result):
    rows: list[TotalsRow] = Field(
        description="Newest year first. Without years, largest total first."
    )


class Disaster(Aid):
    disaster_number: int
    name: str
    declaration_type: str = Field(description="'major_disaster', 'emergency' or 'fire'")
    declared: str = Field(description="Date of the declaration.")
    state: str
    incident_type: str


class DisastersResult(_Result):
    matches: int = Field(description="Disasters found, before `limit`.")
    disasters: list[Disaster]
