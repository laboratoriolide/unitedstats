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

# A part whose text is nearly all links is a menu.
MAX_LINK_SHARE = 0.8
# Titles in the banner of every federal site.
BANNER = re.compile(r"^(Official websites use|Secure) \.gov")

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6", "dt"}
SKIPPED = {
    "script", "style", "nav", "header", "footer", "aside", "form", "svg",
    "noscript", "select", "template", "title",
}  # fmt: skip
# Many pages print their terms and questions in bold, not as headings.
BOLD = {"b", "strong", "button", "summary"}
MAX_BOLD_CHARS = 200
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
    """Collects `parts`: a title, its anchor, and the text under it."""

    def __init__(self, only_main: bool) -> None:
        super().__init__()
        self.parts: list[tuple[str, str, list[str]]] = []
        self.only_main = only_main
        self.inside = not only_main
        self.skipping: list[str] = []
        # The heading or bold text being read, the tag that closes it, and its links.
        self.title: list[str] | None = None
        self.title_tag = ""
        self.links = 0
        self.anchor = ""
        self.above = ""
        # Letters inside links, for each part.
        self.linked: list[int] = []
        self.in_link = False
        # Whether nothing has been printed yet on this line.
        self.line_start = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "main":
            self.inside = True
        if tag in SKIPPED:
            self.skipping.append(tag)
        if self.skipping or not self.inside:
            return
        given = dict(attrs)
        anchor = given.get("id") or (given.get("name") if tag == "a" else None)
        if tag == "a":
            self.links += 1
            self.in_link = True
        if self.title is None and (
            tag in HEADINGS or (tag in BOLD and self.line_start)
        ):
            self.title, self.title_tag, self.links = [], tag, 0
            # An anchor often stands just before its heading.
            self.anchor = anchor or self.anchor
        elif anchor and (tag == "a" or self.title is not None):
            self.anchor = anchor
        elif tag in BLOCKS:
            self._break()

    def handle_endtag(self, tag: str) -> None:
        if tag in self.skipping:
            while self.skipping.pop() != tag:
                pass
            return
        if self.skipping:
            return
        if tag == "a":
            self.in_link = False
        if tag == "main" and self.only_main:
            self.inside = False
        elif self.title is not None and tag == self.title_tag:
            self._close_title()
        elif tag in BLOCKS:
            self._break()

    def handle_data(self, data: str) -> None:
        if self.skipping or not self.inside:
            return
        if self.title is not None:
            self.title.append(data)
        else:
            # Line breaks in the source are only spaces on the page.
            self._print(data.replace("\n", " "))

    def _print(self, text: str) -> None:
        # What comes before the first title is the site's own banner.
        if self.parts:
            self.parts[-1][2].append(text)
            if self.in_link:
                self.linked[-1] += len("".join(text.split()))
        if text.strip():
            self.line_start = False

    def _break(self) -> None:
        if self.title is not None:
            self.title.append(" ")
            return
        self._print("\n")
        self.line_start = True

    def _start(self, title: str) -> None:
        self.parts.append((title, self.anchor, []))
        self.linked.append(0)

    def _close_title(self) -> None:
        title = " ".join("".join(self.title or []).split())
        self.title = None
        if self.title_tag in HEADINGS:
            # Several links in one heading are a menu.
            if title and self.links < 2:
                self.above = title
                self._start(title)
            self.line_start = True
        elif len(title) > MAX_BOLD_CHARS or not re.search(r"[A-Za-z]{2}", title):
            self._print(title)
        else:
            name = f"{self.above} > {title}" if self.above else title
            self._start(name.rstrip(" :."))
            self.line_start = False
        self.anchor = ""


def parse_page(content: bytes, url: str, title: str) -> list[Section]:
    html = content.decode("utf-8", errors="replace")
    page = _Page(only_main=re.search(r"<main[\s>]", html) is not None)
    page.feed(html)
    page.close()
    sections = []
    for (heading, anchor, data), linked in zip(page.parts, page.linked, strict=True):
        text = _tidy("".join(data))
        letters = len("".join(text.split()))
        if len(text) < MIN_CHARS or linked > MAX_LINK_SHARE * letters:
            continue
        if BANNER.search(heading):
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
