from pydantic import BaseModel, Field


class Sheet(BaseModel):
    name: str
    rows: int


class ExportResult(BaseModel):
    link: str | None = Field(description="Where to download the file. Give it whole.")
    path: str | None = Field(description="Where the file was saved, in local use.")
    expires: str | None = Field(description="When the link stops working, in UTC.")
    sheets: list[Sheet]
    citations: list[str]
    warnings: list[str]
