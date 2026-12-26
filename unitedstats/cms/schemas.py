from typing import Literal

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance

Report = Literal["preliminary", "updated"]


class MedicareRow(BaseModel):
    place: str
    period: str = Field(description="A month, '2026-08', or a year, '2025'.")
    beneficiaries: int | None = Field(
        description="People enrolled in Medicare that month. For a year, the average "
        "over its months. Null: hidden by CMS, because a count is 10 or less."
    )
    original_medicare: int | None = Field(description="Also called fee-for-service.")
    medicare_advantage: int | None = Field(
        description="In Medicare Advantage or another health plan."
    )
    medicare_advantage_percent: float | None = Field(
        description="Share of beneficiaries, computed here."
    )
    aged: int | None = Field(description="65 or older.")
    disabled: int | None = Field(
        description="Under 65, with a disability or kidney failure."
    )
    part_d: int | None = Field(
        description="With prescription drug coverage, alone or in a health plan."
    )
    dual_eligible: int | None = Field(
        description="Enrolled in both Medicare and Medicaid, with full or partial "
        "benefits. They are part of beneficiaries."
    )


class MedicareResult(BaseModel):
    rows: list[MedicareRow] = Field(
        description="Newest first; within a period, by rank_by or the most people."
    )
    total_places: int = Field(description="Places found, before `top` was applied.")
    citation: str
    warnings: list[str]
    provenance: list[Provenance]


class MedicaidRow(BaseModel):
    place: str
    period: str = Field(description="A month, '2026-08'.")
    report: Report = Field(
        description="A state reports each month twice. The updated report adds people "
        "covered retroactively, so it is higher."
    )
    total: int | None = Field(description="Medicaid and CHIP together.")
    medicaid: int | None
    chip: int | None = Field(description="Children's Health Insurance Program.")
    children: int | None = Field(description="Children in Medicaid or CHIP.")
    adults: int | None = Field(description="Adults in Medicaid, since July 2024.")
    preliminary_total: int | None = Field(
        description="The total in the month's preliminary report. Use this one, in both "
        "months, to compare the newest month with an earlier one."
    )


class MedicaidResult(BaseModel):
    rows: list[MedicaidRow] = Field(
        description="Newest first; within a month, the place with most people first."
    )
    data_as_of: str | None = Field(description="Date of CMS's release.")
    citation: str
    warnings: list[str]
    provenance: Provenance
