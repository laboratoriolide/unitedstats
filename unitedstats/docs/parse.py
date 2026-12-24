"""Split a web page into its titled parts, and a PDF into its pages."""

import io
import re
from html.parser import HTMLParser
from typing import Any

from unitedstats.docs.schemas import Section

# A longer part is cut between paragraphs, so that a passage fits in an answer.
MAX_CHARS = 4_000
# Shorter ones are menus, page numbers and headings with nothing under them.
MIN_CHARS = 40

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6", "dt"}
SKIPPED = {
    "script", "style", "nav", "header", "footer", "aside", "form", "button", "svg",
    "noscript", "select", "template", "title",
}  # fmt: skip
BLOCKS = {"p", "div", "li", "tr", "br", "dd", "ul", "ol", "table", "blockquote"}
# A line of a table of contents: a title, dots or underscores, and a page number.
LEADER = re.compile(r"(_{4,}|\.{4,}|(\. ){4,})\s*\d*\s*$", re.MULTILINE)


def _tidy(text: str) -> str:
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def _pieces(text: str) -> list[str]:
    pieces = [""]
    for line in text.split("\n"):
        if pieces[-1] and len(pieces[-1]) + len(line) > MAX_CHARS:
            pieces.append("")
        pieces[-1] = f"{pieces[-1]}\n{line}".strip()
    return pieces


class _Page(HTMLParser):
    def __init__(self, only_main: bool) -> None:
        super().__init__()
        self.parts: list[tuple[str, str, list[str]]] = [("", "", [])]
        self.inside = not only_main
        self.only_main = only_main
        self.skipping: list[str] = []
        self.heading: list[str] | None = None
        self.anchor = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "main":
            self.inside = True
        if tag in SKIPPED:
            self.skipping.append(tag)
        if self.skipping or not self.inside:
            return
        given = dict(attrs)
        anchor = given.get("id") or (given.get("name") if tag == "a" else None)
        if tag in HEADINGS:
            self.heading = []
            # An anchor often stands just before its heading.
            self.anchor = anchor or self.anchor
        elif anchor and (tag == "a" or self.heading is not None):
            self.anchor = anchor
        elif tag in BLOCKS:
            self.handle_data("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.skipping:
            while self.skipping.pop() != tag:
                pass
            return
        if self.skipping:
            return
        if tag == "main" and self.only_main:
            self.inside = False
        elif tag in HEADINGS and self.heading is not None:
            title = " ".join("".join(self.heading).split())
            self.heading = None
            if title:
                self.parts.append((title, self.anchor, []))
            self.anchor = ""
        elif tag in BLOCKS:
            self.handle_data("\n")

    def handle_data(self, data: str) -> None:
        if self.skipping or not self.inside:
            return
        if self.heading is not None:
            self.heading.append(data)
        else:
            # Line breaks in the source are only spaces on the page.
            self.parts[-1][2].append(data if data == "\n" else data.replace("\n", " "))


def parse_page(content: bytes, url: str, title: str) -> list[Section]:
    html = content.decode("utf-8", errors="replace")
    page = _Page(only_main=re.search(r"<main[\s>]", html) is not None)
    page.feed(html)
    page.close()
    sections = []
    for heading, anchor, data in page.parts:
        text = _tidy("".join(data))
        if len(text) < MIN_CHARS:
            continue
        address = f"{url}#{anchor}" if anchor else url
        sections += [
            Section(heading=heading or title, text=piece, url=address)
            for piece in _pieces(text)
        ]
    return sections


def _outline(reader: Any) -> dict[int, list[str]]:
    """Page index -> the titles of the document's own outline that start there."""
    found: dict[int, list[str]] = {}

    def walk(items: list[Any]) -> None:
        for item in items:
            if isinstance(item, list):
                walk(item)
                continue
            page = reader.get_destination_page_number(item)
            if page is not None and page >= 0 and item.title:
                found.setdefault(page, []).append(" ".join(item.title.split()))

    walk(reader.outline)
    return found


def parse_pdf(content: bytes, url: str, title: str) -> list[Section]:
    # Only the job that builds the index reads PDFs, so the server does not need this.
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    titles = _outline(reader)
    sections = []
    current = title
    for number, page in enumerate(reader.pages):
        starting = titles.get(number, [])
        text = _tidy(page.extract_text())
        contents = len(LEADER.findall(text)) > 5
        if len(text) >= MIN_CHARS and not contents:
            # A page can end one topic and start others.
            heading = " / ".join(dict.fromkeys([current, *starting]))
            sections.append(
                Section(
                    heading=f"{heading} (PDF page {number + 1})",
                    text=text,
                    url=f"{url}#page={number + 1}",
                )
            )
        if starting:
            current = starting[-1]
    return sections


def parse(content: bytes, url: str, title: str) -> list[Section]:
    read = parse_pdf if url.endswith(".pdf") else parse_page
    return read(content, url, title)
