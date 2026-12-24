"""Where the text of the documents is kept, and how it is searched.

A weekly job writes it to one file on the `docs` branch of this repository. Reading
500 pages of PDF takes too long to do while someone waits, and the agencies are spared
the traffic. Set UNITEDSTATS_DOCS_FILE to use a file of your own instead.
"""

import asyncio
import gzip
import math
import os
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import NotFound
from unitedstats.core.http import get_file
from unitedstats.docs.documents import BY_ID, POINTERS, Agency, Pointer
from unitedstats.docs.schemas import Library, Section, StoredDocument

LIBRARY_URL = (
    "https://raw.githubusercontent.com/laboratoriolide/unitedstats-mcp/docs/"
    "library.json.gz"
)
CACHE_SECONDS = 6 * 60 * 60
# A title says what a section is about, so its words count as this many in the text.
HEADING_WEIGHT = 5
# How much more a section counts if its title is exactly what was asked, and if the
# question names its document, as in "family in the CPS".
EXACT_TITLE = 2.5
NAMED_DOCUMENT = 1.5


class Entry(NamedTuple):
    section_id: str
    document: StoredDocument
    section: Section
    words: Counter[str]
    length: int


class Shelf(NamedTuple):
    """The library, ready to search."""

    entries: list[Entry]
    positions: dict[str, int]
    # Word -> number of sections that have it.
    spread: Counter[str]
    average_length: float
    retrieved_at: datetime


def stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


# Words of a question that do not say what it is about.
COMMON = frozenset(
    stem(word)
    for word in """
    a about an and are as at be been by can did do does for from get has have how i in
    into is it of on or say should than that the their there these they this to us use
    used versus vs was we what when where which who why with between
    bea bls bureau census fed calculate calculated count counted define defined
    definition difference documentation explain handbook mean meaning measure measured
    method methodology official survey term acs cps nipa g17 g19 hpi
    """.split()  # noqa: SIM905
)


def words(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9]+", text.lower().replace("'s", ""))]


def query_words(query: str) -> list[str]:
    """The words that say what the question is about, or all if none do."""
    found = list(dict.fromkeys(words(query)))
    return [w for w in found if w not in COMMON] or found


def titles(heading: str) -> list[set[str]]:
    """The words of each title in a heading, without what is in brackets."""
    plain = re.sub(r"\([^)]*\)", " ", heading)
    return [set(words(title)) for title in re.split(r" / | > ", plain)]


def location() -> str:
    return "local file" if os.environ.get("UNITEDSTATS_DOCS_FILE") else LIBRARY_URL


def unpack(content: bytes) -> Library:
    return Library.model_validate_json(gzip.decompress(content))


def pack(library: Library) -> bytes:
    return gzip.compress(library.model_dump_json().encode(), mtime=0)


def arrange(library: Library, retrieved_at: datetime) -> Shelf:
    entries = []
    for document in library.documents:
        # The file can be newer than this server, or older.
        if document.doc_id not in BY_ID:
            continue
        for number, section in enumerate(document.sections, 1):
            counted = Counter(words(section.text))
            for word in words(section.heading):
                counted[word] += HEADING_WEIGHT
            entries.append(
                Entry(
                    f"{document.doc_id}:{number}",
                    document,
                    section,
                    counted,
                    counted.total(),
                )
            )
    spread: Counter[str] = Counter()
    for entry in entries:
        spread.update(entry.words.keys())
    return Shelf(
        entries,
        {entry.section_id: at for at, entry in enumerate(entries)},
        spread,
        sum(entry.length for entry in entries) / max(1, len(entries)),
        retrieved_at,
    )


async def load() -> tuple[Shelf, bool]:
    """The library, and whether it was already in memory."""
    key = f"docs|{location()}"
    kept: Shelf | None = cache.get(key)
    if kept is not None:
        return kept, True
    own = os.environ.get("UNITEDSTATS_DOCS_FILE")
    if own:
        content, retrieved_at = Path(own).read_bytes(), datetime.now(UTC)
    else:
        try:
            content, retrieved_at, _ = await get_file(LIBRARY_URL)
        except NotFound as exc:
            raise NotFound("The document library has not been built yet.") from exc
    shelf = await asyncio.to_thread(lambda: arrange(unpack(content), retrieved_at))
    cache.put(key, shelf, CACHE_SECONDS)
    return shelf, False


def search(shelf: Shelf, query: str, agency: Agency | None, top: int) -> list[Entry]:
    """BM25, over the sections that have at least half of the words asked for."""
    wanted = query_words(query)
    asked = set(words(query.replace("G.", "G").replace("g.", "g")))
    total = len(shelf.entries)
    scored = []
    for entry in shelf.entries:
        if agency and BY_ID[entry.document.doc_id].agency != agency:
            continue
        present = [word for word in wanted if word in entry.words]
        if not present or 2 * len(present) < len(wanted):
            continue
        score = 0.0
        for word in present:
            rarity = math.log(
                1 + (total - shelf.spread[word] + 0.5) / (shelf.spread[word] + 0.5)
            )
            count = entry.words[word]
            size = 0.25 + 0.75 * entry.length / shelf.average_length
            score += rarity * count * 2.2 / (count + 1.2 * size)
        score *= len(present) / len(wanted)
        if set(wanted) in titles(entry.section.heading):
            score *= EXACT_TITLE
        if asked & set(entry.document.doc_id.split("-")):
            score *= NAMED_DOCUMENT
        scored.append((score, entry))
    scored.sort(key=lambda pair: -pair[0])
    return [entry for _, entry in scored[:top]]


def pointers(query: str, top: int) -> list[Pointer]:
    wanted = set(query_words(query))
    scored = [
        (len(wanted & set(words(f"{page.title} {page.topics}"))), page)
        for page in POINTERS
    ]
    best = max(score for score, _ in scored)
    return [page for score, page in scored if score and score == best][:top]


def excerpt(text: str, query: str, size: int) -> str:
    """The stretch of `text` with the most words of the query."""
    if len(text) <= size:
        return text
    wanted = set(query_words(query))
    starts = [m.start() for m in re.finditer(r"(?<=[.\n])\s*\S", text)] or [0]
    best = max(
        [0, *starts],
        key=lambda at: (len(wanted & set(words(text[at : at + size]))), -at),
    )
    piece = text[best : best + size].strip()
    if best + size < len(text):
        piece = piece.rsplit(" ", 1)[0] + " ..."
    return f"... {piece}" if best else piece
