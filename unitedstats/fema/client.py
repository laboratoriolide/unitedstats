"""Reads two OpenFEMA datasets, one row per disaster each, and joins them."""

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import partial
from typing import Any, Literal, NamedTuple

from unitedstats.core import cache
from unitedstats.core.errors import InvalidInput, NotFound, UpstreamError
from unitedstats.core.http import get_json
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together
from unitedstats.fema.constants import (
    CACHE_SECONDS,
    COVID,
    DECLARATION_TYPES,
    DECLARATIONS,
    FIRST_INDIVIDUAL_ASSISTANCE,
    FIRST_PUBLIC_ASSISTANCE,
    LICENCE,
    MAX_DISASTERS,
    MAX_ROWS,
    NOTICE,
    PAGE_SIZE,
    SUMMARIES,
    Dataset,
    DeclarationType,
    GroupBy,
)
from unitedstats.fema.schemas import (
    Disaster,
    DisastersResult,
    TotalsResult,
    TotalsRow,
)

OrderBy = Literal["newest", "largest"]
STORM = r"(?:hurricane|typhoon|tropical (?:storm|depression|cyclone))"
UNITS = "U.S. dollars, not adjusted for inflation"
WARNINGS = [
    (
        "Amounts are totals to date for the disasters declared in each period, not what "
        "was spent in it. Those of recent disasters still grow."
    ),
    (
        "FEMA's Individual Assistance, Public Assistance and Hazard Mitigation only. "
        "Flood insurance, SBA loans and the aid of other agencies are not included."
    ),
    (
        "The amounts come from FEMA's case system, not from its accounts, and can "
        "differ from its official financial reports."
    ),
    (
        "Each declaration covers one state, territory or tribe, so one hurricane can "
        "count several times, and FEMA can give it another incident type in each: "
        "Helene is a 'Tropical Storm' in North Carolina."
    ),
]


class Filters(NamedTuple):
    """What to keep. Names are already written as FEMA writes them."""

    states: list[str] | None
    start_year: int | None
    end_year: int | None
    incident_types: list[str] | None
    declaration_types: list[DeclarationType] | None

    def keep(self, d: Disaster) -> bool:
        year = int(d.declared[:4])
        return (
            (self.states is None or d.state in self.states)
            and (self.start_year is None or year >= self.start_year)
            and (self.end_year is None or year <= self.end_year)
            and (self.incident_types is None or d.incident_type in self.incident_types)
            and (
                self.declaration_types is None
                or d.declaration_type in self.declaration_types
            )
        )


class Data(NamedTuple):
    disasters: list[Disaster]
    # Two-letter code -> name.
    states: dict[str, str]
    provenance: Provenance


def params(dataset: Dataset) -> dict[str, str]:
    return {
        "$select": ",".join(dataset.fields),
        "$top": str(PAGE_SIZE),
        "$count": "true",
        "$orderby": "disasterNumber",
    }


async def _fetch(dataset: Dataset) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    total = None
    while True:
        query = params(dataset)
        if rows:
            query["$skip"] = str(len(rows))
        payload = await get_json(dataset.url, query)
        try:
            page = payload[dataset.entity]
            count = int(payload["metadata"]["count"])
            numbers = [row["disasterNumber"] for row in page]
            if not isinstance(page, list) or any(
                not isinstance(n, int) for n in numbers
            ):
                raise TypeError
        except (KeyError, TypeError, ValueError) as exc:
            raise UpstreamError("FEMA answered in an unexpected shape.") from exc
        if total is None:
            total = count
        if count != total or count > 100_000:
            raise UpstreamError(
                f"FEMA's count changed or is too large for {dataset.title}."
            )
        if not page or len(set(numbers)) != len(numbers) or seen.intersection(numbers):
            raise UpstreamError(
                f"FEMA has {total} rows in {dataset.title} but sent {len(rows)} "
                "distinct rows before an empty or repeated page."
            )
        rows.extend(page)
        seen.update(numbers)
        if len(rows) == total:
            return rows
        if len(rows) > total:
            raise UpstreamError(f"FEMA sent more than {total} rows in {dataset.title}.")


def _sum(values: Iterable[float | None]) -> float | None:
    """The sum of the values there are, or None if there are none."""
    known = [v for v in values if v is not None]
    return round(sum(known), 2) if known else None


def _disaster(row: dict[str, Any], amounts: dict[str, Any]) -> Disaster:
    parts = [
        amounts.get(name)
        for name in (
            "totalAmountIhpApproved",
            "totalObligatedAmountPa",
            "totalObligatedAmountHmgp",
        )
    ]
    return Disaster(
        disaster_number=row["disasterNumber"],
        name=row["disasterName"].strip(),
        declaration_type=DECLARATION_TYPES[row["declarationType"].strip()],
        declared=row["declarationDate"][:10],
        state=row["stateName"].strip(),
        incident_type=row["incidentType"].strip(),
        people_approved=amounts.get("totalNumberIaApproved"),
        individual_assistance=parts[0],
        public_assistance=parts[1],
        hazard_mitigation=parts[2],
        total_assistance=_sum(parts),
    )


async def load() -> Data:
    data, cached = await cache.load(DECLARATIONS.url, _read, CACHE_SECONDS)
    return data._replace(
        provenance=data.provenance.model_copy(update={"cached": cached})
    )


async def _read() -> Data:
    declarations, summaries = await together(
        [partial(_fetch, DECLARATIONS), partial(_fetch, SUMMARIES)]
    )
    try:
        amounts = {row["disasterNumber"]: row for row in summaries}
        disasters = [
            _disaster(row, amounts.get(row["disasterNumber"], {}))
            for row in declarations
        ]
        states = {r["stateCode"].strip(): r["stateName"].strip() for r in declarations}
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise UpstreamError(f"FEMA sent a row this server cannot read: {exc}") from exc
    return Data(
        disasters,
        states,
        Provenance(
            source="openfema-api",
            url=SUMMARIES.url,
            queried_at=datetime.now(UTC),
            cached=False,
            licence=LICENCE,
            notice=NOTICE,
        ),
    )


def _match(wanted: list[str], names: dict[str, str], what: str) -> list[str]:
    """FEMA's spelling of each name. `names` maps lowercase spellings to it."""
    if not wanted:
        raise InvalidInput(f"Give at least one {what}, or leave it out for all.")
    unknown = [w for w in wanted if w.strip().lower() not in names]
    if unknown:
        raise InvalidInput(
            f"FEMA has no {what} {', '.join(map(repr, unknown))}. It has: "
            f"{', '.join(sorted(set(names.values())))}."
        )
    return sorted({names[w.strip().lower()] for w in wanted})


def check_years(start: int | None, end: int | None) -> None:
    if start is not None and end is not None and start > end:
        raise InvalidInput(f"The start, {start}, is after the end, {end}.")


def check_limit(limit: int) -> None:
    if not 1 <= limit <= MAX_DISASTERS:
        raise InvalidInput(f"limit goes from 1 to {MAX_DISASTERS}.")


def resolve(
    data: Data,
    states: list[str] | None,
    start_year: int | None,
    end_year: int | None,
    incident_types: list[str] | None,
    declaration_types: list[DeclarationType] | None,
) -> Filters:
    check_years(start_year, end_year)
    if declaration_types == []:
        raise InvalidInput("Give at least one declaration type, or leave it out.")
    if states is not None:
        spellings = {n.lower(): n for n in data.states.values()}
        spellings |= {code.lower(): n for code, n in data.states.items()}
        states = _match(states, spellings, "state")
    if incident_types is not None:
        kinds = {d.incident_type.lower(): d.incident_type for d in data.disasters}
        incident_types = _match(incident_types, kinds, "incident type")
    return Filters(states, start_year, end_year, incident_types, declaration_types)


def cite(provenance: Provenance) -> str:
    return (
        "Federal Emergency Management Agency (FEMA), OpenFEMA Datasets: "
        f"{DECLARATIONS.title} and {SUMMARIES.title}. Retrieved from "
        f"{DECLARATIONS.page} and {SUMMARIES.page} on "
        f"{provenance.queried_at:%Y-%m-%d, %H:%M} UTC."
    )


def _select(data: Data, filters: Filters) -> list[Disaster]:
    found = [d for d in data.disasters if filters.keep(d)]
    if not found:
        first = min(d.declared for d in data.disasters)
        last = max(d.declared for d in data.disasters)
        raise NotFound(
            f"FEMA has no such disaster. Its declarations run from {first} to {last}."
        )
    return found


def static_warnings(first_year: int | None) -> list[str]:
    """Those that do not depend on the disasters found, so the scripts give them too."""
    if first_year is not None and first_year >= FIRST_INDIVIDUAL_ASSISTANCE:
        return WARNINGS
    return [
        *WARNINGS,
        (
            "FEMA gives Public Assistance and Hazard Mitigation in full only for "
            f"disasters declared from {FIRST_PUBLIC_ASSISTANCE} on, and Individual "
            f"Assistance from {FIRST_INDIVIDUAL_ASSISTANCE} on. Do not compare the "
            "amounts of earlier years with later ones."
        ),
    ]


def _warnings(disasters: list[Disaster], covid_shown: bool) -> list[str]:
    warnings = list(static_warnings(min(int(d.declared[:4]) for d in disasters)))
    missing = sum(d.total_assistance is None for d in disasters)
    if missing:
        warnings.append(
            f"FEMA gives no amounts for {missing} of these {len(disasters)} "
            "declarations. Sums leave them out: it does not mean there was no aid."
        )
    covid = [d for d in disasters if d.incident_type == COVID]
    if covid and not covid_shown:
        amount = _sum(d.total_assistance for d in covid) or 0
        warnings.append(
            f"{len(covid)} of these declarations, with ${amount:,.0f} of the total, are "
            f"for COVID-19 (incident type '{COVID}'). Say so if you give the total."
        )
    return warnings


async def get_totals(
    group_by: list[GroupBy],
    states: list[str] | None,
    start_year: int | None,
    end_year: int | None,
    incident_types: list[str] | None,
    declaration_types: list[DeclarationType] | None,
) -> TotalsResult:
    data = await load()
    found = _select(
        data,
        resolve(data, states, start_year, end_year, incident_types, declaration_types),
    )
    groups: dict[tuple[int | None, str | None, str | None], list[Disaster]] = {}
    for d in found:
        key = (
            int(d.declared[:4]) if "year" in group_by else None,
            d.state if "state" in group_by else None,
            d.incident_type if "incident_type" in group_by else None,
        )
        groups.setdefault(key, []).append(d)
    if len(groups) > MAX_ROWS:
        raise InvalidInput(
            f"That is {len(groups)} rows, and the limit is {MAX_ROWS}. Ask for fewer "
            "years or states."
        )
    rows = [
        TotalsRow(
            year=year,
            state=state,
            incident_type=kind,
            declarations=len(group),
            major_disasters=_count(group, "major_disaster"),
            emergencies=_count(group, "emergency"),
            fires=_count(group, "fire"),
            people_approved=_people(group),
            individual_assistance=_sum(d.individual_assistance for d in group),
            public_assistance=_sum(d.public_assistance for d in group),
            hazard_mitigation=_sum(d.hazard_mitigation for d in group),
            total_assistance=_sum(d.total_assistance for d in group),
        )
        for (year, state, kind), group in groups.items()
    ]
    rows.sort(
        key=lambda r: (
            -r.year if r.year else -(r.total_assistance or 0),
            r.state or "",
            r.incident_type or "",
        )
    )
    warnings = _warnings(found, bool(incident_types) or "incident_type" in group_by)
    this_year = data.provenance.queried_at.year
    if any(r.year == this_year for r in rows):
        warnings = [*warnings, f"{this_year} is not over."]
    return TotalsResult(
        rows=rows,
        units=UNITS,
        citation=cite(data.provenance),
        warnings=warnings,
        provenance=data.provenance,
    )


def _count(group: list[Disaster], kind: DeclarationType) -> int:
    return sum(d.declaration_type == kind for d in group)


def _people(group: list[Disaster]) -> int | None:
    known = [d.people_approved for d in group if d.people_approved is not None]
    return sum(known) if known else None


def storm_name(query: str) -> str | None:
    """The 'helene' of 'Hurricane Helene', or None if no type of storm comes first."""
    # Letters, spaces and hyphens only, so that it can go in a pattern as it is.
    found = re.fullmatch(rf"(?:super |post-)?{STORM} +([a-z][a-z -]*)", query)
    return found[1] if found else None


def storm_pattern(name: str) -> str:
    """Finds the storm under any type. A whole word, and never 'IAN FIRE'."""
    return rf"\b{STORM}s?\b.*\b{name}\b"


async def search_disasters(
    query: str | None,
    states: list[str] | None,
    start_year: int | None,
    end_year: int | None,
    incident_types: list[str] | None,
    declaration_types: list[DeclarationType] | None,
    order_by: OrderBy,
    limit: int,
) -> DisastersResult:
    check_limit(limit)
    data = await load()
    found = _select(
        data,
        resolve(data, states, start_year, end_year, incident_types, declaration_types),
    )
    storm = None
    if query is not None:
        text = query.strip().lower()
        storm = storm_name(text)
        found = [
            d
            for d in found
            if text in d.name.lower()
            or text == str(d.disaster_number)
            or (storm and re.search(storm_pattern(storm), d.name.lower()))
        ]
        if not found:
            raise NotFound(
                f"No disaster is called {query!r}. FEMA names storms, such as 'HURRICANE "
                "IAN', but calls most floods and tornadoes by their type only: use "
                "incident_types, states and years for those."
            )
    warnings = _warnings(found, covid_shown=True)
    if storm:
        warnings.append(
            f"Matched on the name {storm.title()} with any type of storm, because FEMA "
            "can call one storm a hurricane in one state and a tropical storm in "
            "another. Names return in other years: check the dates."
        )
    if order_by == "newest":
        found.sort(key=lambda d: (d.declared, d.disaster_number), reverse=True)
    else:
        found.sort(key=lambda d: (-(d.total_assistance or 0), d.disaster_number))
    return DisastersResult(
        matches=len(found),
        disasters=found[:limit],
        units=UNITS,
        citation=cite(data.provenance),
        warnings=warnings,
        provenance=data.provenance,
    )
