"""Finds the ERS files on their pages and downloads them.

ERS puts the years covered in some file names, so an address does not last.
"""

import html
import re
from datetime import datetime
from typing import NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, UpstreamError
from unitedstats.core.http import get_file, get_page
from unitedstats.core.models import Provenance
from unitedstats.ers import constants
from unitedstats.ers.constants import ALL_STATES, NATION, STATES


class Link(NamedTuple):
    url: str
    name: str
    # What the page says next to the file, as YYYY-MM-DD.
    updated: str | None
    next_update: str | None


class File(NamedTuple):
    link: Link
    content: bytes
    retrieved_at: datetime
    last_modified: datetime | None
    cached: bool = False


def find_links(page: str, name: str) -> list[Link]:
    links = []
    pattern = (
        rf'href="((?:{re.escape(constants.SITE)})?/media/\d+/({name})(?:\?[^"]*)?)"'
    )
    for match in re.finditer(pattern, page):
        address = html.unescape(match[1])
        # The dates of a file come after its links and before the next file's title.
        about = page[match.end() :].partition("<h3")[0]
        dates = {
            label: day
            for day, label in re.findall(
                r'<time datetime="(\d{4}-\d\d-\d\d)">\s*(Last|Next) Update', about
            )
        }
        links.append(
            Link(
                address if address.startswith("http") else constants.SITE + address,
                match[2],
                dates.get("Last"),
                dates.get("Next"),
            )
        )
    return links


async def links_on(page_url: str, name: str) -> list[Link]:
    page: str | None = cache.get(page_url)
    if page is None:
        page = (await get_page(page_url)).content.decode("utf-8", "replace")
    links = find_links(page, name)
    if not links:
        raise UpstreamError(f"{page_url} no longer links to the file this tool reads.")
    cache.put(page_url, page, constants.CACHE_SECONDS)
    return links


async def load(link: Link) -> File:
    hit: File | None = cache.get(link.url)
    if hit is not None:
        return hit._replace(cached=True)
    download = await get_file(link.url)
    file = File(link, download.content, download.retrieved_at, download.last_modified)
    cache.put(link.url, file, constants.CACHE_SECONDS)
    return file


def provenance(files: list[File], limits: str | None = None) -> Provenance:
    return Provenance(
        source="usda-ers",
        url=" ".join(file.link.url for file in files),
        queried_at=min(file.retrieved_at for file in files),
        cached=all(file.cached for file in files),
        limits=limits,
        licence=constants.LICENCE,
    )


def resolve_places(places: list[str]) -> list[str]:
    """Postal codes, with US for the nation. "all states" stands for every state."""
    by_name = {name.lower(): code for name, code in STATES.items()}
    by_name |= {code.lower(): code for code in STATES.values()}
    by_name |= dict.fromkeys(("us", "usa", "u.s.", NATION.lower()), "US")
    codes: list[str] = []
    for place in places:
        key = " ".join(place.lower().split())
        if key == ALL_STATES:
            codes += STATES.values()
        elif key in by_name:
            codes.append(by_name[key])
        else:
            raise InvalidInput(
                f"{place!r} is not a state. Give a state's name or postal code, "
                f"{NATION!r} or {ALL_STATES!r}."
            )
    if not codes:
        raise InvalidInput("Give at least one place.")
    return list(dict.fromkeys(codes))


def place_name(code: str) -> str:
    return next((name for name, c in STATES.items() if c == code), NATION)


def check_years(start_year: int | None, end_year: int | None) -> None:
    if start_year and end_year and start_year > end_year:
        raise InvalidInput("start_year is after end_year.")
