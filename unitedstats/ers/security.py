"""Food security of U.S. households, from the workbook behind ERS's charts."""

import asyncio
import io
import re
from collections.abc import Iterator
from typing import Any, NamedTuple

from openpyxl import load_workbook

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.ers import constants
from unitedstats.ers.constants import NATION, SECURITY_FILE, SECURITY_PAGE, STATES
from unitedstats.ers.files import (
    File,
    check_years,
    links_on,
    load,
    place_name,
    provenance,
    resolve_places,
)
from unitedstats.ers.schemas import FoodSecurity, FoodSecurityResult

ALL = "All households"
CHILDREN = "Children, by the food security of their household"
ENDED = (
    "USDA ended this report in September 2025, so 2024 is the last year ERS has "
    "published. There is no official figure for later years."
)
DEFINITION = (
    "Food insecure means low or very low food security: at times in the year the "
    "household could not be sure of enough food. It is not the same as hunger."
)


class Tables(NamedTuple):
    national: list[FoodSecurity]
    states: list[FoodSecurity]


def _number(value: Any) -> float | None:
    """Some 2024 figures are text that starts with a no-break space."""
    if value is None or isinstance(value, (int, float)):
        return value
    text = value.strip().replace(",", "")
    return None if text in ("", "N/A") else float(text)


def _records(sheet: Any) -> Iterator[dict[str, Any]]:
    """The rows under the line that starts with Year, by column name."""
    lines = sheet.iter_rows(values_only=True)
    header = next(line for line in lines if line[0] == "Year")
    names = [re.sub(r"\s*\N{EN DASH}\s*", "-", str(n or "")).strip() for n in header]
    for line in lines:
        if re.match(r"\d{4}", str(line[0] or "")):
            yield dict(zip(names, line, strict=True))


def _required(record: dict[str, Any], name: str) -> float:
    value = _number(record[name])
    if value is None:
        raise ValueError(f"no {name} for {record['Year']}")
    return value


def _group(record: dict[str, Any]) -> str:
    parts = [record[c] for c in ("Category", "Subcategory", "Sub-subcategory")]
    return ": ".join(p.strip() for p in parts if p and p.strip() != "Not applicable")


def parse(content: bytes) -> Tables:
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        national = [
            FoodSecurity(
                place=NATION,
                group=_group(r),
                period=str(r["Year"]),
                food_insecure_percent=value,
                food_insecure_margin_of_error=None,
                very_low_food_security_percent=_number(
                    r["Very low food security-percent"]
                ),
                very_low_margin_of_error=None,
                total_thousands=_number(r["Total"]),
                food_insecure_thousands=_number(r["Food insecure-1,000"]),
            )
            for r in _records(book["Food security all households"])
            if (value := _number(r["Food insecure-percent"])) is not None
        ]
        national += [
            FoodSecurity(
                place=NATION,
                group=CHILDREN,
                period=str(r["Year"]),
                food_insecure_percent=_required(r, "Food-insecure households-percent"),
                food_insecure_margin_of_error=None,
                very_low_food_security_percent=None,
                very_low_margin_of_error=None,
                total_thousands=_number(r["Total"]),
                food_insecure_thousands=_number(r["Food-insecure households-1,000"]),
            )
            for r in _records(book["Child food security trends"])
            if r["Category"].startswith("Children")
        ]
        states = []
        for r in _records(book["Food security by State"]):
            code = r["State"].strip()
            # "U.S. total" in some periods and "U.S." in others.
            nation = code.startswith("U.S.")
            if not nation and code not in STATES.values():
                raise ValueError(f"unknown state {code!r}")
            states.append(
                FoodSecurity(
                    place=place_name(code),
                    group=ALL,
                    period=r["Year"].strip().replace("\N{EN DASH}", "-"),
                    food_insecure_percent=round(
                        _required(r, "Food insecurity prevalence"), 1
                    ),
                    food_insecure_margin_of_error=round(
                        _required(r, "Food insecurity-margin of error"), 2
                    ),
                    very_low_food_security_percent=round(
                        _required(r, "Very low food security prevalence"), 1
                    ),
                    very_low_margin_of_error=round(
                        _required(r, "Very low food security-margin of error"), 2
                    ),
                    total_thousands=None,
                    food_insecure_thousands=None,
                )
            )
    except Exception as exc:
        # openpyxl raises many kinds of error on a file it cannot read.
        raise UpstreamError(
            f"The ERS food security workbook has an unexpected layout: {exc!r}"
        ) from exc
    if not national or not states:
        raise UpstreamError("The ERS food security workbook has an empty table.")
    return Tables(national, states)


async def _load() -> tuple[File, Tables]:
    file = await load((await links_on(SECURITY_PAGE, SECURITY_FILE))[0])
    key = f"tables {file.link.url}"
    tables: Tables | None = cache.get(key)
    if tables is None:
        tables = await asyncio.to_thread(parse, file.content)
        cache.put(key, tables, constants.CACHE_SECONDS)
    return file, tables


def match_group(wanted: str, groups: list[str]) -> list[str]:
    text = " ".join(wanted.lower().split())
    words = re.findall(r"[a-z0-9]+", text)
    # The closest reading wins: "with children" must not bring "with no children".
    found = (
        [g for g in groups if g.lower() == text]
        or [g for g in groups if text and g.lower().startswith(text)]
        or [g for g in groups if text and text in g.lower()]
        or [g for g in groups if words and all(w in g.lower() for w in words)]
    )
    if not found:
        raise InvalidInput(f"No group {wanted!r}. Groups: {'; '.join(groups)}.")
    return found


def period_end(period: str) -> int:
    return int(period[-4:])


async def get_security(
    places: list[str] | None = None,
    group: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> FoodSecurityResult:
    codes = resolve_places(places or [NATION])
    check_years(start_year, end_year)
    by_state = codes != ["US"]
    if by_state and group:
        raise InvalidInput(
            "ERS has groups of households for the nation only. Leave out `group`, or "
            f"ask for {NATION!r} alone."
        )
    file, tables = await _load()
    table = tables.states if by_state else tables.national
    last = max(period_end(row.period) for row in table)
    warnings = [DEFINITION, ENDED]

    if by_state:
        names = {place_name(code) for code in codes} | {NATION}
        rows = [row for row in table if row.place in names]
        # One period of states, or all the years of the nation, unless asked.
        start_year = start_year or end_year or last
        warnings += [
            (
                "State figures are averages of three years. Two averages that share "
                "years cannot be compared as if they were separate."
            ),
            (
                "Margins of error are at the 90 percent level. Before ranking or "
                "comparing states, run calc_difference_test."
            ),
        ]
    else:
        groups = list(dict.fromkeys(row.group for row in reversed(table)))
        chosen = match_group(group, groups) if group else [ALL]
        rows = [row for row in table if row.group in chosen]
        warnings.append(
            "This table has no margins of error, so do not call a small change "
            "significant."
        )
    rows = [
        row
        for row in rows
        if (start_year or 0) <= period_end(row.period) <= (end_year or last)
    ]
    if not rows:
        first = min(period_end(row.period) for row in table)
        raise NotFound(f"ERS has this table for {first} to {last} only. {ENDED}")
    rows.sort(key=lambda row: (-period_end(row.period), -row.food_insecure_percent))
    if len(rows) > constants.MAX_OBSERVATIONS:
        raise InvalidInput("That is too many rows. Ask for fewer years or states.")
    return FoodSecurityResult(
        rows=rows,
        citation=(
            f"{constants.AGENCY}, Food Security in the U.S., with data from the "
            f"Current Population Survey Food Security Supplement, {SECURITY_PAGE}, "
            f"retrieved {file.retrieved_at:%Y-%m-%d}."
        ),
        warnings=warnings,
        provenance=provenance([file]),
    )
