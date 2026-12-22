"""Provenance block that every result carries."""

from datetime import datetime

from pydantic import BaseModel, Field


class Provenance(BaseModel):
    source: str = Field(description="Short name of the upstream API.")
    url: str = Field(description="The upstream URL the request went to.")
    queried_at: datetime = Field(description="When the upstream request was made.")
    cached: bool = Field(description="Whether this came from the server's cache.")
    limits: str | None = Field(default=None, description="Any cap that applied.")
    notice: str | None = Field(
        default=None, description="Statement the publisher requires with its data."
    )
