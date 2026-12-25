"""Ties a script of reproduce_code to dated copies, so its figures never change.

A builder of scripts that takes `pins` asks it for the address of the copy, writes that
address in place of the agency's, and passes the result to `fix`, which makes the
scripts unpack the copy and compare its checksum.
"""

import json
import re
from datetime import date

from unitedstats.archive import store
from unitedstats.archive.files import BY_ID
from unitedstats.archive.schemas import Copy
from unitedstats.archive.tools import choose_copies, vintages_of
from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.reproduce.schemas import ReproductionCode, Script

FETCH = "# 1. Fetch"
PYTHON = """\
# Checksum of each dated copy that UnitedStats kept.
SHA256 = {sums}


def unpack(packed):
    content = gzip.decompress(packed)
    if hashlib.sha256(content).hexdigest() not in SHA256:
        raise SystemExit("This is not the copy the script was written for.")
    return content


"""
R = """\
# Checksum of each dated copy that UnitedStats kept.
sha256 <- c({sums})

unpack <- function(path) {{
  connection <- gzfile(path, "rb")
  content <- readBin(connection, "raw", n = {size})
  close(connection)
  if (!as.character(openssl::sha256(content)) %in% sha256) {{
    stop("This is not the copy the script was written for.")
  }}
  writeBin(content, path)
}}

"""


def _replace(pattern: str, new: str, code: str, times: int = 0) -> str:
    code, count = re.subn(pattern, new, code, count=times)
    assert count, f"a script with dated copies has {pattern}"
    return code


class Pins:
    """The copies public at the end of a day, for one call of reproduce_code."""

    def __init__(self, copies: list[Copy], as_of: str) -> None:
        self._copies = copies
        self._as_of = as_of
        self._used: dict[str, Copy] = {}
        self._warnings: dict[str, list[str]] = {}
        try:
            self.day = date.fromisoformat(as_of)
        except ValueError as exc:
            raise InvalidInput("as_of must be a date such as 2026-12-23.") from exc

    def copy(self, file_id: str, what: str) -> Copy:
        """`what`: the data, for the error when no copies of it are kept."""
        if file_id not in BY_ID:
            raise InvalidInput(
                f"No dated copies are kept of {what}. Without as_of, the script reads "
                "the agency's current figures. us_list_archive names what is kept."
            )
        vintages = vintages_of(self._copies, file_id)
        if not vintages:
            raise NotFound(f"The archive has no copy of {file_id} yet.")
        chosen, warnings = choose_copies(vintages, self._as_of)
        self._used[file_id] = chosen[0].copy
        self._warnings[file_id] = warnings
        return chosen[0].copy

    def url(self, file_id: str, what: str) -> str:
        return f"{store.BLOBS_URL}/{self.copy(file_id, what).blob}"

    def _fix(self, script: Script, copies: list[Copy]) -> Script:
        sums = [copy.sha256 for copy in copies]
        code = script.code
        if script.language == "python":
            code = _replace(
                r"\nimport (?!csv)", r"\nimport gzip\nimport hashlib\g<0>", code, 1
            )
            code = _replace(r"response\.read\(\)", r"unpack(\g<0>)", code)
            helper = PYTHON.format(sums=json.dumps(sums, indent=4))
        else:
            code = _replace(
                r"req_perform\(path = (\w+)\)\n", r"\g<0>UNPACK(\1)\n", code
            )
            # With the indentation of the line where the request starts. Without a name,
            # R prints the response.
            code = _replace(
                r"(?m)^( *)(request\((?:.*\n)+?)UNPACK",
                r"\1response <- \2\1unpack",
                code,
            )
            helper = R.format(
                sums=",\n  ".join(["", *map(json.dumps, sums)]).lstrip(",") + "\n",
                size=max(copy.size for copy in copies),
            )
        assert code.count(FETCH) == 1
        extra = ["openssl"] if script.language == "r" else []
        return script.model_copy(
            update={
                "code": code.replace(FETCH, helper + FETCH),
                "packages": sorted([*script.packages, *extra]),
            }
        )

    def fix(self, result: ReproductionCode) -> ReproductionCode:
        """The same scripts, reading the copies whose addresses they already have."""
        # A calculation joins several scripts, each with its own files.
        used = {
            file_id: copy
            for file_id, copy in self._used.items()
            if copy.blob in result.scripts[0].code
        }
        kept = [
            f"The figures are those public on {self._as_of}: {BY_ID[file_id].title}. "
            f"The script reads the copy UnitedStats kept on {copy.retrieved_at:%Y-%m-%d}"
            ", so it gives the same figures even if the agency revises them."
            for file_id, copy in used.items()
        ]
        warnings = [text for file_id in used for text in self._warnings[file_id]]
        notices = [BY_ID[file_id].notice for file_id in used]
        notes = [*kept, *warnings, *result.notes, *filter(None, notices)]
        return result.model_copy(
            update={
                "source_url": " ".join(
                    f"{store.BLOBS_URL}/{copy.blob}" for copy in used.values()
                ),
                "scripts": [
                    self._fix(script, list(used.values())) for script in result.scripts
                ],
                "notes": list(dict.fromkeys(notes)),
            }
        )
