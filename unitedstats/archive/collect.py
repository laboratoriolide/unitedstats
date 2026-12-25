"""Download every file and keep a copy of those that changed.

    python -m unitedstats.archive.collect FOLDER

FOLDER holds index.json from the previous run. A file that fails does not stop the
others, and the command exits with an error at the end so that someone looks.
"""

import asyncio
import hashlib
import sys
from collections.abc import Iterable
from pathlib import Path

from unitedstats.archive import store
from unitedstats.archive.files import FILES
from unitedstats.archive.model import ArchivedFile
from unitedstats.archive.schemas import Copy

# www.census.gov asks robots for this pause (robots.txt, read 2026-12-23).
PAUSE_SECONDS = 3


def _check_readable(file: ArchivedFile, content: bytes) -> None:
    if file.read(content, file.example_series) is None:
        raise ValueError(f"kept, but {file.example_series} is not in the newest copy")


async def keep(file: ArchivedFile, folder: Path) -> str:
    """Check one file, keep it if it changed, and say what happened."""
    download = await file.download()
    digest = hashlib.sha256(download.content).hexdigest()
    index = store.load_index(folder)
    latest = next(
        (c for c in reversed(index.copies) if c.file_id == file.file_id), None
    )
    if latest and latest.sha256 == digest:
        latest.last_seen_at = download.retrieved_at
        store.save_index(folder, index)
        # Again on every run: read only once, a problem would look solved a day later.
        _check_readable(file, download.content)
        return "unchanged"
    blob = store.write_copy(
        folder, file.file_id, download.retrieved_at, download.content
    )
    index.copies.append(
        Copy(
            file_id=file.file_id,
            source_url=file.url,
            blob=blob,
            sha256=digest,
            size=len(download.content),
            retrieved_at=download.retrieved_at,
            last_seen_at=download.retrieved_at,
            last_modified=download.last_modified,
        )
    )
    store.save_index(folder, index)
    # Read it only now: a copy we cannot read yet is still worth keeping.
    _check_readable(file, download.content)
    return f"new copy, {len(download.content):,} bytes"


async def collect(folder: Path, files: Iterable[ArchivedFile] = FILES) -> list[str]:
    """Returns the files that had a problem."""
    failed = []
    for number, file in enumerate(files):
        if number:
            await asyncio.sleep(PAUSE_SECONDS)
        try:
            outcome = await keep(file, folder)
        # One bad file must not cost the others their copy.
        except Exception as exc:  # noqa: BLE001
            failed.append(file.file_id)
            outcome = f"PROBLEM: {type(exc).__name__}: {exc}"
        print(f"{file.file_id}: {outcome}", flush=True)
    return failed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if problems := asyncio.run(collect(Path(sys.argv[1]))):
        sys.exit(f"Problems with: {', '.join(problems)}")
