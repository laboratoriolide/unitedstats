import asyncio
from datetime import UTC, datetime

import pytest
from pypdf import PdfWriter

from unitedstats.core import cache
from unitedstats.core.errors import NotFound
from unitedstats.core.http import Download
from unitedstats.docs import collect, library, parse
from unitedstats.docs.documents import BY_ID, DOCUMENTS
from unitedstats.docs.schemas import Library, Section, StoredDocument
from unitedstats.docs.tools import us_read_doc, us_search_docs

PAGE = b"""<html><head><title>Not this</title></head><body>
<nav><h2>Menu</h2><p>Links that must never be part of any definition at all.</p></nav>
<main><h1>Definitions</h1>
<a id="house"></a><h3>Household</h3>
<p>All the people who occupy a housing unit,
related or not.</p><p>One person alone counts.</p>
<h3 id="fam">Family</h3><div>Two or more people related by birth, marriage or
adoption.<script>var x = 1;</script></div>
<h3>Empty</h3></main><footer><p>Contact the office with any question you have.</p>
</footer></body></html>"""


def test_page_is_split_by_heading():
    household, family = parse.parse(PAGE, "https://x.gov/a.html", "Terms")
    assert household == Section(
        heading="Household",
        text="All the people who occupy a housing unit, related or not.\n"
        "One person alone counts.",
        url="https://x.gov/a.html#house",
    )
    assert family.url.endswith("#fam")
    assert family.text == "Two or more people related by birth, marriage or adoption."


def test_bold_terms_are_titles_and_menus_are_not():
    page = b"""<div>An official website of the United States government site.</div>
    <h3>Secure .gov websites use HTTPS</h3><p>A lock means a safe connection to us.</p>
    <h3>G.17</h3><p><a href="/x">Current release</a> <a href="/y">Historical data files</a>
    <a href="/z">Release dates</a></p>
    <h4><a href="/a">About</a> <a href="/b">RSS</a></h4><h2>Terms</h2>
    <p><b>General Imports:</b> Goods that arrive, <b>whatever</b> their use may be.</p>
    <button>What is an index?</button><div>A number that compares prices of two periods.</div>
    """
    found = parse.parse(page, "https://x.gov/a", "T")
    assert [(s.heading, s.text) for s in found] == [
        ("Terms > General Imports", "Goods that arrive, whatever their use may be."),
        ("Terms > What is an index?", "A number that compares prices of two periods."),
    ]


def test_long_part_is_cut_between_paragraphs():
    body = "".join(f"<p>{n} {'word ' * 100}</p>" for n in range(20))
    parts = parse.parse(f"<h2>Long</h2>{body}".encode(), "https://x.gov/a", "T")
    assert len(parts) > 1
    assert all(p.heading == "Long" and len(p.text) <= parse.MAX_CHARS for p in parts)


def test_pdf_pages_take_the_titles_of_the_outline(monkeypatch, tmp_path):
    writer = PdfWriter()
    for _ in range(4):
        writer.add_blank_page(100, 100)
    writer.add_outline_item(title="Rent", page_number=1)
    writer.add_outline_item(title="Income", page_number=3)
    writer.write(tmp_path / "a.pdf")
    texts = iter(
        ["Rent ______ 2\n" * 8, "What a tenant pays. " * 5, "More. " * 20, "Pay. " * 20]
    )
    monkeypatch.setattr("pypdf.PageObject.extract_text", lambda _: next(texts))
    content = (tmp_path / "a.pdf").read_bytes()
    found = parse.parse(content, "https://x.gov/a.pdf", "Doc")
    # The table of contents is left out.
    assert [s.heading for s in found] == [
        "Doc / Rent (PDF page 2)",
        "Rent (PDF page 3)",
        "Rent / Income (PDF page 4)",
    ]
    assert found[0].url == "https://x.gov/a.pdf#page=2"


def stored(doc_id, *sections):
    return StoredDocument(
        doc_id=doc_id,
        title="Title",
        retrieved_at=datetime(2026, 12, 21, tzinfo=UTC),
        sections=[
            Section(heading=heading, text=text, url=f"https://x.gov/{doc_id}#{n}")
            for n, (heading, text) in enumerate(sections, 1)
        ],
    )


@pytest.fixture
def shelf(monkeypatch, tmp_path):
    file = tmp_path / "library.json.gz"
    documents = [
        stored(
            "census-cps-definitions",
            ("Household", "All the people who occupy a housing unit."),
            ("Family", "Two or more related people in one household."),
            ("Long", "Filler text here. " * 100 + "Subfamilies are inside. " * 3),
        ),
        stored("fhfa-hpi-faq", ("Repeat sales", "The same house, sold twice.")),
        stored("not-in-this-version", ("Household", "Unknown household document.")),
    ]
    file.write_bytes(library.pack(Library(documents=documents)))
    monkeypatch.setenv("UNITEDSTATS_DOCS_FILE", str(file))
    cache.clear()
    yield file
    cache.clear()


def search(query, **arguments):
    return asyncio.run(us_search_docs(query, **arguments))


def test_the_section_about_the_word_comes_first(shelf):
    result = search("How does Census define households?")
    assert [p.section_id for p in result.passages] == [
        "census-cps-definitions:1",
        "census-cps-definitions:2",
    ]
    first = result.passages[0]
    assert first.complete and first.excerpt.startswith("All the people")
    assert "2026-12-21" in first.citation and "x.gov" in first.citation
    assert result.provenance.licence and not result.provenance.notice


def test_the_section_with_that_title_wins(shelf):
    first = search("What is a family in the CPS?").passages[0]
    assert first.heading == "Family"


def test_question_in_spanish(shelf):
    passages = search("¿Cómo define el Census un hogar?").passages
    assert passages[0].heading == "Household"


def test_agency_notice_comes_with_its_text(shelf):
    result = search("repeat sales", agency="fhfa")
    assert "neither endorsed" in result.provenance.notice
    assert not search("repeat sales", agency="census").passages


def test_excerpt_shows_the_stretch_with_the_word(shelf):
    passage = search("subfamily").passages[0]
    assert not passage.complete and "Subfamilies" in passage.excerpt


def test_nothing_found_warns_against_memory(shelf):
    result = search("zebra stripes")
    assert not result.passages and "from memory" in result.warnings[0]


def test_bls_gives_the_page_only(shelf):
    result = search("How is the unemployment rate measured?")
    assert result.pages_to_open[0].url.endswith("/cps/home.htm")
    assert not search("consumer price index", agency="bls").passages


def test_reading_on_stops_at_the_end_of_the_document(shelf):
    result = asyncio.run(us_read_doc("census-cps-definitions:1", 2))
    assert [s.heading for s in result.sections] == ["Household", "Family"]
    assert result.next_section_id == "census-cps-definitions:3"
    last = asyncio.run(us_read_doc("census-cps-definitions:3", 5))
    assert len(last.sections) == 1 and last.next_section_id is None
    with pytest.raises(NotFound):
        asyncio.run(us_read_doc("census-cps-definitions:9"))


def test_a_failed_or_equal_document_keeps_its_text(monkeypatch, tmp_path):
    documents = (BY_ID["census-cps-definitions"], BY_ID["frb-g19-about"])
    file = tmp_path / "kept" / "library.json.gz"
    monkeypatch.setattr(collect, "PAUSE_SECONDS", 0)

    def run(day, broken=""):
        async def download(url, page):
            assert page
            if broken and broken in url:
                raise NotFound("gone")
            return Download(PAGE, datetime(2026, 12, day, tzinfo=UTC))

        monkeypatch.setattr(collect, "get_file", download)
        return asyncio.run(collect.collect(file, documents))

    assert run(1) == []
    first = file.read_bytes()
    assert run(8) == [] and file.read_bytes() == first
    assert run(9, broken="g19") == ["frb-g19-about"]
    assert file.read_bytes() == first


def test_document_ids_are_unique():
    assert len(BY_ID) == len(DOCUMENTS)
    assert all(url.startswith("https://") for d in DOCUMENTS for url in d.urls)
