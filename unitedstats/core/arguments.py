"""Limits on the size of what a caller sends.

A tool that loops over a huge number or list holds up every other caller, and the time
limit cannot stop it: the loop never pauses to let the limit act.
"""

from typing import Any, get_args

from unitedstats.core.errors import InvalidInput

MAX_TEXT = 10_000
# Every US state, or a page of figures to check, is well below this.
MAX_ITEMS = 300
LAST_YEAR = 9999
DEFAULT_TOP = 10


def _check_year(value: Any, name: str) -> None:
    try:
        # A year sent as text is read as a number later on.
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return
    if not 0 <= number <= LAST_YEAR:
        raise InvalidInput(f"{name} is not a year. Write four digits, such as 2025.")


def check(value: Any, name: str = "arguments") -> None:
    """Refuse text, lists and years that no real call needs, at any depth."""
    if isinstance(value, dict):
        if len(value) > MAX_ITEMS:
            raise InvalidInput(f"{name} has over {MAX_ITEMS} entries.")
        for key, inner in value.items():
            check(inner, str(key)[:80])
        return
    if isinstance(value, list):
        if len(value) > MAX_ITEMS:
            raise InvalidInput(
                f"{name} has {len(value):,} items, and the limit is {MAX_ITEMS}. Split "
                "the call, or use a group such as 'all states' where the tool has one."
            )
        for inner in value:
            check(inner, name)
        return
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise InvalidInput(
            f"{name} has {len(value):,} characters, and the limit is {MAX_TEXT:,}."
        )
    if "year" in name.lower():
        _check_year(value, name)


def rows_to_keep(
    rank_by: str | None, top: int | None, lowest: bool, choices: Any
) -> int:
    """How many rows a ranking keeps. `choices` is the Literal of the rank_by values.

    `top` or `lowest` without an order would do nothing, and the caller would take the
    first row of a full list for the winner.
    """
    if rank_by is None and (top is not None or lowest):
        raise InvalidInput(
            "top and lowest need rank_by, which says what to rank by: "
            f"{', '.join(get_args(choices))}."
        )
    if top is None:
        return DEFAULT_TOP
    if top < 1:
        raise InvalidInput("top must be 1 or more.")
    return top
