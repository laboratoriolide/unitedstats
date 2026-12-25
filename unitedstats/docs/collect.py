"""Download every document and write their text to one file.

    python -m unitedstats.docs.collect FILE

FILE can hold the text of the previous run: a document that fails or did not change
keeps it. The command exits with an error at the end if any failed, so that someone
looks.
"""

import asyncio
import sys
from datetime import datetime
from pathlib import Path

from unitedstats.core.http import get_file
from unitedstats.docs import library
from unitedstats.docs.documents import DOCUMENTS, Document
from unitedstats.docs.parse import parse
from unitedstats.docs.schemas import Library, Section, StoredDocument

# www.census.gov asks robots for this pause (robots.txt, read 2026-12-24).
PAUSE_SECONDS = 3


async def read(document: Document) -> StoredDocument:
    sections: list[Section] = []
    retrieved_at: datetime | None = None
    for number, url in enumerate(document.urls):
        if number:
            await asyncio.sleep(PAUSE_SECONDS)
        download = await get_file(url, page=not url.endswith(".pdf"))
        found = await asyncio.to_thread(parse, download.content, url, document.title)
        if not found:
            raise ValueError(f"no text in {url}")
        sections += found
        retrieved_at = retrieved_at or download.retrieved_at
    assert retrieved_at is not None
    return StoredDocument(
        doc_id=document.doc_id,
        title=document.title,
        retrieved_at=retrieved_at,
        sections=sections,
    )


async def collect(file: Path, documents: tuple[Document, ...] = DOCUMENTS) -> list[str]:
    """Returns the documents that had a problem."""
    before = library.unpack(file.read_bytes()) if file.exists() else Library()
    kept = {document.doc_id: document for document in before.documents}
    failed = []
    result = []
    for number, document in enumerate(documents):
        if number:
            await asyncio.sleep(PAUSE_SECONDS)
        old = kept.get(document.doc_id)
        new: StoredDocument | None = None
        # One bad document must not cost the others their text.
        try:
            new = await read(document)
        except Exception as exc:  # noqa: BLE001
            failed.append(document.doc_id)
            outcome = f"PROBLEM: {type(exc).__name__}: {exc}"
        else:
            same = old is not None and old.sections == new.sections
            size = sum(len(section.text) for section in new.sections)
            outcome = (
                f"{'unchanged' if same else 'new text'}, "
                f"{len(new.sections)} sections, {size:,} characters"
            )
            if same:
                new = old
        print(f"{document.doc_id}: {outcome}", flush=True)
        if chosen := new or old:
            result.append(chosen)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(library.pack(Library(documents=result)))
    return failed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if problems := asyncio.run(collect(Path(sys.argv[1]))):
        sys.exit(f"Problems with: {', '.join(problems)}")
