"""Checks on what the caller asks for. The tools and the scripts share them."""

import re
from typing import NamedTuple

from unitedstats.bea.constants import REGIONS, STATES
from unitedstats.core.errors import InvalidInput

NATIONAL_ID = re.compile(r"[TU]\d{3,5}[A-Z]{0,2}")
NATIONAL_NUMBER = re.compile(r"(?:TABLE )?(\d)\.(\d{1,2})(?:\.(\d{1,2}))?([A-Z]?)")
REGIONAL_ID = re.compile(r"(SAINC|SQINC|SAGDP|SQGDP|SAPCE)\d{1,2}[HNS]?")
AREAS = {name.lower(): name for name in (*STATES.values(), *REGIONS)} | {
    code.lower(): name for code, name in STATES.items()
}


class Window(NamedTuple):
    """The periods to keep: a range of years, or else the newest `last_n`."""

    last_n: int
    start_year: int | None
    end_year: int | None

    def keep(self, periods: list[str]) -> list[str]:
        """The periods wanted, newest first, from a list in the file's order."""
        newest_first = sorted(periods, reverse=True)
        if self.start_year is None and self.end_year is None:
            return newest_first[: self.last_n]
        first, last = self.start_year or 0, self.end_year or 9999
        return [p for p in newest_first if first <= int(p[:4]) <= last]


def window(last_n: int, start_year: int | None, end_year: int | None) -> Window:
    if last_n < 1:
        raise InvalidInput("last_n must be 1 or more.")
    if start_year and end_year and start_year > end_year:
        raise InvalidInput("start_year is after end_year.")
    return Window(last_n, start_year, end_year)


def national_table(table: str) -> str:
    """BEA's file ID for a table: '1.1.1' and 'T10101' are the same one."""
    text = table.strip().upper().rstrip(".")
    if NATIONAL_ID.fullmatch(text):
        return text
    if match := NATIONAL_NUMBER.fullmatch(text):
        section, group, item, letter = match.groups()
        return f"T{section}{int(group):02d}{int(item or 0):02d}{letter}"
    raise InvalidInput(
        f"Not a national table: {table!r}. Give an ID such as T10101 or a number such "
        "as 1.1.1. bea_search_tables finds them."
    )


def regional_table(table: str) -> tuple[str, str]:
    """A regional table and the zip file that holds it."""
    text = table.strip().upper()
    if text in ("SARPP", "SARPI", "SAIRPD"):
        return text, "SARPP"
    if text == "SASUMMARY":
        return text, text
    if match := REGIONAL_ID.fullmatch(text):
        return text, match[1]
    raise InvalidInput(
        f"Not a state table: {table!r}. Give an ID such as SAINC1 or SARPP. "
        "bea_search_tables finds them."
    )


def is_regional(table: str) -> bool:
    return table.strip().upper().startswith(("SA", "SQ"))


def areas(names: list[str] | None) -> list[str] | None:
    """Full area names from names or postal codes. None or empty means all states."""
    if not names:
        return None
    unknown = [n for n in names if n.strip().lower() not in AREAS]
    if unknown:
        raise InvalidInput(
            f"Not a state or BEA region: {', '.join(unknown)}. Use names or postal "
            "codes, such as Iowa or IA, or US for the country."
        )
    return list(dict.fromkeys(AREAS[n.strip().lower()] for n in names))
