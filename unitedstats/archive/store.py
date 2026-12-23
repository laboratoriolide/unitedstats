"""Where the copies are.

The daily job keeps them in this repository on GitHub: the index on the `archive`
branch, the copies as files attached to one release per year. Both are public, so the
server reads them with no account. Set UNITEDSTATS_ARCHIVE_DIR to use a folder with
the same layout instead.
"""

import gzip
import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path

from unitedstats.archive.schemas import Copy, Index
from unitedstats.core import cache
from unitedstats.core.errors import NotFound, UpstreamError
from unitedstats.core.http import get_file

REPOSITORY = "laboratoriolide/unitedstats-mcp"
INDEX_URL = f"https://raw.githubusercontent.com/{REPOSITORY}/archive/index.json"
BLOBS_URL = f"https://github.com/{REPOSITORY}/releases/download"
INDEX_CACHE_SECONDS = 15 * 60


def _folder() -> Path | None:
    folder = os.environ.get("UNITEDSTATS_ARCHIVE_DIR")
    return Path(folder) if folder else None


def index_location() -> str:
    return "local folder" if _folder() else INDEX_URL


def copy_location(copy: Copy) -> str:
    return copy.blob if _folder() else f"{BLOBS_URL}/{copy.blob}"


async def read_index() -> Index:
    folder = _folder()
    if folder:
        return load_index(folder)
    index: Index | None = cache.get(INDEX_URL)
    if index is None:
        try:
            content = (await get_file(INDEX_URL)).content
        except NotFound as exc:
            raise NotFound("The archive has no copies yet.") from exc
        index = Index.model_validate_json(content)
        cache.put(INDEX_URL, index, INDEX_CACHE_SECONDS)
    return index


async def read_copy(copy: Copy) -> bytes:
    folder = _folder()
    if folder:
        packed = (folder / copy.blob).read_bytes()
    else:
        packed = (await get_file(copy_location(copy))).content
    content = gzip.decompress(packed)
    if hashlib.sha256(content).hexdigest() != copy.sha256:
        raise UpstreamError(f"The kept copy {copy.blob} does not match its checksum.")
    return content


def load_index(folder: Path) -> Index:
    path = folder / "index.json"
    if not path.exists():
        return Index()
    return Index.model_validate_json(path.read_bytes())


def save_index(folder: Path, index: Index) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / "index.json.tmp"
    temporary.write_text(index.model_dump_json(indent=1) + "\n")
    temporary.replace(folder / "index.json")


def write_copy(folder: Path, file_id: str, when: datetime, content: bytes) -> str:
    """Save the gzipped copy and return its place in the archive."""
    when = when.astimezone(UTC)
    # One folder, and one release, per year: a release holds up to 1,000 files.
    blob = f"archive-{when:%Y}/{file_id}-{when:%Y%m%dT%H%M%SZ}.gz"
    path = folder / blob
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(content, mtime=0))
    return blob
