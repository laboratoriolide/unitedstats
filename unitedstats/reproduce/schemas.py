from typing import Literal

from pydantic import BaseModel, Field

Language = Literal["python", "r"]


class Script(BaseModel):
    language: Language
    code: str = Field(description="A complete script, ready to run.")
    packages: list[str] = Field(description="Packages to install first.")


class ReproductionCode(BaseModel):
    tool: str
    source_url: str = Field(description="The address the scripts call.")
    scripts: list[Script]
    notes: list[str] = Field(
        description="Units, warnings, and how a script differs from the tool. Each "
        "script has them at its top."
    )
