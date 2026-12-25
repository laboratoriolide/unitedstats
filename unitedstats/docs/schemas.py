from datetime import datetime

from pydantic import BaseModel, Field

from unitedstats.core.models import Provenance


class Section(BaseModel):
    """A titled part of a web page, or one page of a PDF, as kept in the index."""

    heading: str
    text: str
    url: str


class StoredDocument(BaseModel):
    doc_id: str
    title: str
    # When this text was first read. It stays while the text does not change.
    retrieved_at: datetime
    sections: list[Section]


class Library(BaseModel):
    documents: list[StoredDocument] = []


class Passage(BaseModel):
    section_id: str = Field(description="Pass it to us_read_doc for the full text.")
    agency: str
    document: str
    heading: str
    excerpt: str = Field(description="The agency's own words. '...' marks a cut.")
    complete: bool = Field(description="Whether the excerpt is the whole section.")
    citation: str


class PageLink(BaseModel):
    title: str
    url: str


class DocsSearchResult(BaseModel):
    query: str
    passages: list[Passage] = Field(description="Closest first.")
    pages_to_open: list[PageLink] = Field(
        description="BLS pages on the topic. This server cannot read them: give the "
        "link, and do not say what they contain."
    )
    warnings: list[str]
    provenance: Provenance


class ReadSection(BaseModel):
    section_id: str
    heading: str
    text: str
    url: str


class DocsReadResult(BaseModel):
    agency: str
    document: str
    sections: list[ReadSection]
    next_section_id: str | None = Field(
        description="Where the document continues. None at its end."
    )
    citation: str
    provenance: Provenance
