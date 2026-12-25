from typing import Any

from pydantic import BaseModel, Field


class Step(BaseModel):
    tool: str = Field(description="Tool to run with call_tool.")
    purpose: str
    arguments: dict[str, Any] = Field(
        description="Pass these to call_tool as given. Where they are empty and "
        "`purpose` says so, fill them from the step before."
    )


class TopicMatch(BaseModel):
    label: str
    matched_terms: list[str]
    steps: list[Step]
    caveats: list[str]


class NotCovered(BaseModel):
    label: str
    agency: str
    url: str


class ClosestTool(BaseModel):
    tool: str
    description: str


class QueryPlan(BaseModel):
    question: str
    read_as: str | None = Field(
        default=None,
        description="How a question in Spanish was read, in English words. Empty for "
        "a question in English.",
    )
    topics: list[TopicMatch] = Field(description="Best match first.")
    not_covered: list[NotCovered] = Field(
        description="Parts of the question this server has no data for yet, and the "
        "agency that publishes them."
    )
    closest_tools: list[ClosestTool] = Field(
        default=[],
        description="Only when no phrase of the question is in the map: the tools whose descriptions "
        "share the most words with the question. They may not fit it.",
    )
    guidance: list[str]
