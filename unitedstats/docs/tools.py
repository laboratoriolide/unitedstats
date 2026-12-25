import textwrap
from typing import Annotated

from fastmcp.tools import tool
from pydantic import Field

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.models import Provenance
from unitedstats.docs import library
from unitedstats.docs.documents import AGENCIES, BY_ID, Agency
from unitedstats.docs.library import Entry, Shelf
from unitedstats.docs.schemas import (
    DocsReadResult,
    DocsSearchResult,
    PageLink,
    Passage,
    ReadSection,
)

READ_ONLY = {"readOnlyHint": True}
MAX_QUERY_CHARS = 300
EXCERPT_CHARS = 900
MAX_POINTERS = 3


def _citation(entry: Entry) -> str:
    document = BY_ID[entry.document.doc_id]
    heading = textwrap.shorten(entry.section.heading, 150, placeholder=" ...")
    return (
        f'{AGENCIES[document.agency]}, {document.title}, "{heading}", '
        f"{entry.section.url}, text of {entry.document.retrieved_at:%Y-%m-%d}."
    )


def _provenance(shelf: Shelf, cached: bool, entries: list[Entry]) -> Provenance:
    used = [BY_ID[entry.document.doc_id] for entry in entries]
    licences = dict.fromkeys(d.licence for d in used if d.licence)
    notices = dict.fromkeys(d.notice for d in used if d.notice)
    return Provenance(
        source="unitedstats-docs",
        url=library.location(),
        queried_at=shelf.retrieved_at,
        cached=cached,
        limits="Copies of the agencies' documents, checked for changes once a week.",
        licence=" ".join(licences) or None,
        notice=" ".join(notices) or None,
    )


@tool(annotations=READ_ONLY)
async def us_search_docs(
    query: str,
    agency: Agency | None = None,
    top: Annotated[int, Field(ge=1, le=10)] = 5,
) -> DocsSearchResult:
    """Find how a US agency defines or measures something, in its own words.

    Searches the official definitions, glossaries and methods of the Census Bureau
    (ACS, CPS, population estimates, foreign trade), the Bureau of Economic Analysis
    (glossary, national accounts handbook), the Federal Reserve Board (industrial
    production, consumer credit) and FHFA (house price index), and returns passages
    with a citation. For BLS it only gives the page to open. Name the concept in a
    few words, in English or Spanish, such as "gross rent" or "imputed rent owner-occupied housing".
    Keywords: definition, what does it mean, what counts as, methodology, how is it
    calculated, documentation, handbook, glossary, concept, what is included.
    """
    query = query[:MAX_QUERY_CHARS]
    if not library.concept(query):
        raise InvalidInput("Give a few words to search for.")
    shelf, cached = await library.load()
    entries = library.search(shelf, query, agency, top)
    pages = library.pointers(query, MAX_POINTERS) if agency in (None, "bls") else []
    warnings = []
    if not entries:
        warnings.append(
            "No document has a passage on this. Say so: do not give a definition from "
            "memory as if it were the agency's."
        )
    missing = [
        word
        for word in library.concept(query)
        if entries and not any(word in entry.words for entry in entries)
    ]
    if missing:
        warnings.append(f"No passage here has the word {', '.join(missing)}.")
    if len({BY_ID[e.document.doc_id].agency for e in entries}) > 1:
        warnings.append(
            "The passages come from different agencies, which can define the same word "
            "differently. Use the one that publishes the figure."
        )
    return DocsSearchResult(
        query=query,
        passages=[
            Passage(
                section_id=entry.section_id,
                agency=AGENCIES[BY_ID[entry.document.doc_id].agency],
                document=BY_ID[entry.document.doc_id].title,
                heading=entry.section.heading,
                excerpt=library.excerpt(entry.section.text, query, EXCERPT_CHARS),
                complete=len(entry.section.text) <= EXCERPT_CHARS,
                citation=_citation(entry),
            )
            for entry in entries
        ],
        pages_to_open=[PageLink(title=p.title, url=p.url) for p in pages],
        warnings=warnings,
        provenance=_provenance(shelf, cached, entries),
    )


@tool(annotations=READ_ONLY)
async def us_read_doc(
    section_id: str, sections: Annotated[int, Field(ge=1, le=5)] = 1
) -> DocsReadResult:
    """Read the full text of a section that us_search_docs found.

    `sections` also returns the ones after it, up to 5 in all, for a definition that
    runs on to the next page.
    Keywords: full definition, read the methodology, continue reading, next page.
    """
    shelf, cached = await library.load()
    at = shelf.positions.get(section_id)
    if at is None:
        raise NotFound(
            f"No section {section_id!r}. Section IDs come from us_search_docs and can "
            "change when the agency updates the document."
        )
    first = shelf.entries[at]
    rest = [e for e in shelf.entries[at:] if e.document is first.document]
    chosen = rest[:sections]
    document = BY_ID[first.document.doc_id]
    return DocsReadResult(
        agency=AGENCIES[document.agency],
        document=document.title,
        sections=[
            ReadSection(
                section_id=entry.section_id,
                heading=entry.section.heading,
                text=entry.section.text,
                url=entry.section.url,
            )
            for entry in chosen
        ],
        next_section_id=rest[sections].section_id if len(rest) > sections else None,
        citation=_citation(first),
        provenance=_provenance(shelf, cached, chosen),
    )
