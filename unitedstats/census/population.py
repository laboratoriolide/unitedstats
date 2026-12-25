"""Yearly population estimates and what changed them: births, deaths and migration.

Each year Census publishes a new "vintage", which revises every year back to 2020.
The nation, regions, divisions and states come out in December or January, and the
counties in March, so for a few months the newest vintages differ. One call always
answers from one vintage, so that its figures can be compared.
"""

import csv
import re
from datetime import UTC, datetime
from typing import NamedTuple

from unitedstats.census import acs, constants, files
from unitedstats.census.schemas import (
    PopulationObservation,
    PopulationPlace,
    PopulationResult,
    RankBy,
)
from unitedstats.core import cache
from unitedstats.core.arguments import rows_to_keep
from unitedstats.core.errors import InvalidInput, NotFound

FIRST_VINTAGE = 2021
FIRST_YEAR = 2020
# The newest years when this was written, 2026-12-25: counties come out in March. The
# server looks for later ones itself.
KNOWN_YEAR = 2026
COUNTY_KNOWN_YEAR = 2025
MAX_OBSERVATIONS = 600
# Census ranks counties by percent only from this size on, in its press release of
# March 26, 2026: "Population of 20,000 or more in 2024 and 2025".
LARGE_COUNTY = 20_000
COUNTY = "050"
PUERTO_RICO = "0400000US72"
PUERTO_RICO_WARNING = (
    "The U.S. total does not include Puerto Rico. Its moves to and from the states count "
    "as international migration."
)
CONNECTICUT_COUNTY = "0500000US09"
CONNECTICUT_WARNING = (
    "Connecticut's county figures are for planning regions in recent vintages, not its "
    "eight former counties. Do not compare the two."
)
# Result field -> start of the column name, which ends in the year.
COLUMNS = {
    "population": "POPESTIMATE",
    "change": "NPOPCHG",
    "births": "BIRTHS",
    "deaths": "DEATHS",
    "natural_change": "NATURALCHG",
    "international_migration": "INTERNATIONALMIG",
    "domestic_migration": "DOMESTICMIG",
    "net_migration": "NETMIG",
    "residual": "RESIDUAL",
}
# Columns of a place's code, by summary level. The code ends the GEO_ID.
CODES = {
    "010": (),
    "020": ("REGION",),
    "030": ("DIVISION",),
    "040": ("STATE",),
    "050": ("STATE", "COUNTY"),
}


class Place(NamedTuple):
    geo_id: str
    name: str
    base: int | None
    years: dict[int, dict[str, int | None]]


def url(vintage: int, counties: bool) -> str:
    folder = f"{constants.POPULATION_FILES}/2020-{vintage}"
    if counties:
        return f"{folder}/counties/totals/co-est{vintage}-alldata.csv"
    # The first vintage's name is the only one in lowercase.
    ending = "alldata" if vintage == 2021 else "ALLDATA"
    return f"{folder}/state/totals/NST-EST{vintage}-{ending}.csv"


def parse(content: bytes) -> list[Place]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    heading, _, body = text.partition("\n")
    # The state files write NPOPCHG_, and vintage 2021 wrote NATURALINC.
    heading = heading.replace("NPOPCHG_", "NPOPCHG").replace("NATURALINC", "NATURALCHG")
    names = heading.strip().split(",")
    years = [
        int(name.removeprefix("POPESTIMATE"))
        for name in names
        if re.fullmatch(r"POPESTIMATE\d{4}", name)
    ]
    if not years:
        raise ValueError("no POPESTIMATE columns")
    places = []
    for row in csv.DictReader(body.splitlines(), names):
        level = row["SUMLEV"].zfill(3)
        name = row.get("NAME") or row["CTYNAME"]
        if level == COUNTY:
            name = f"{name}, {row['STNAME']}"
        places.append(
            Place(
                f"{level}0000US" + "".join(row[column] for column in CODES[level]),
                name,
                _number(row["ESTIMATESBASE2020"]),
                {
                    year: {
                        field: _number(row[f"{column}{year}"])
                        for field, column in COLUMNS.items()
                    }
                    for year in years
                },
            )
        )
    return places


def _number(text: str) -> int | None:
    return None if text.strip() in {"", "X"} else int(text)


async def _latest(counties: bool) -> int:
    key = f"population-latest|{counties}"
    known: int | None = cache.get(key)
    if known:
        return known
    newest = datetime.now(UTC).year
    for vintage in range(newest, newest - 3, -1):
        try:
            await files.load(url(vintage, counties), parse)
        except NotFound:
            continue
        cache.put(key, vintage, constants.CACHE_SECONDS)
        return vintage
    raise NotFound(f"No population files found for {newest - 2} to {newest}.")


def read_places(geographies: list[str]) -> tuple[acs.Selection, set[bool]]:
    """What is asked for, and which files have it: True is the county file."""
    selection = acs.read_geographies(geographies)
    levels = {geo_id[:3] for geo_id in selection.geo_ids}
    levels |= {level for level, _ in selection.groups}
    if not levels <= set(CODES):
        raise InvalidInput(
            "The population estimates here cover the nation, regions, divisions, "
            "states and counties, not cities or metro areas. census_get_acs has those."
        )
    # Counties are written "Harris County, Texas"; no other name has a comma.
    return selection, {level == COUNTY for level in levels} | {
        "," in name for name in selection.names
    }


def _find(selection: acs.Selection, known: list[Place], vintage: int) -> list[Place]:
    found = [
        p
        for level, state in selection.groups
        for p in known
        if acs.in_group(p.geo_id, level, state)
    ]
    by_id = {p.geo_id: p for p in known}
    by_name = {p.name.lower(): p for p in known}
    for geo_id in selection.geo_ids:
        if geo_id not in by_id:
            raise NotFound(f"Vintage {vintage} has no entry for {geo_id}.")
        found.append(by_id[geo_id])
    for name in selection.names:
        # The file writes "Northeast Region".
        place = by_name.get(name.lower()) or by_name.get(f"{name.lower()} region")
        if place is None:
            start, _, state = name.lower().partition(",")
            near = [
                p.name
                for p in known
                if start in p.name.lower() and p.name.lower().endswith(state.strip())
            ][:8]
            hint = (
                f"Close names: {'; '.join(near)}."
                if near
                else "Write a county as 'Harris County, Texas'. Cities and metro areas "
                "are not here; census_get_acs has them."
            )
            raise NotFound(f"Vintage {vintage} has no entry for {name!r}. {hint}")
        found.append(place)
    return list({p.geo_id: p for p in found}.values())


def _observation(year: int, row: dict[str, int | None]) -> PopulationObservation:
    population, change = row["population"], row["change"]
    percent = None
    if year > FIRST_YEAR and population is not None and change is not None:
        before = population - change
        percent = round(100 * change / before, 4) if before else None
    return PopulationObservation(
        year=year,
        changes_since="2020-04-01" if year == FIRST_YEAR else f"{year - 1}-07-01",
        percent_change=percent,
        **row,
    )


def check_ranking(rank_by: RankBy | None, years: list[int] | None) -> None:
    if rank_by is None:
        return
    if years and len(set(years)) > 1:
        raise InvalidInput("Give one year to rank by.")
    if years == [FIRST_YEAR] and rank_by != "population":
        raise InvalidInput(
            "The changes for 2020 cover April to June only, so they are not ranked."
        )


async def get_population(
    geographies: list[str],
    years: list[int] | None,
    rank_by: RankBy | None,
    top: int | None,
    lowest: bool,
    min_population: int,
    vintage: int | None,
) -> PopulationResult:
    selection, kinds = read_places(geographies)
    check_ranking(rank_by, years)
    keep = rows_to_keep(rank_by, top, lowest, RankBy)
    if vintage is not None and vintage < FIRST_VINTAGE:
        raise InvalidInput(f"Vintages are read from {FIRST_VINTAGE} on.")
    chosen = vintage or min([await _latest(kind) for kind in kinds])
    try:
        loaded = [await files.load(url(chosen, kind), parse) for kind in sorted(kinds)]
    except NotFound as exc:
        newest = min([await _latest(kind) for kind in kinds])
        raise NotFound(
            f"Vintage {chosen} is not published for these places. The latest is "
            f"{newest}."
        ) from exc

    asked = sorted(set(years or [chosen]), reverse=True)
    outside = [year for year in asked if not FIRST_YEAR <= year <= chosen]
    if outside:
        raise InvalidInput(
            f"Vintage {chosen} covers {FIRST_YEAR} to {chosen}, not "
            f"{', '.join(map(str, outside))}. Census publishes earlier decades in "
            "other files that this server does not read."
        )

    # The county file repeats the states, so each file gives only its own levels.
    known = [
        place
        for kind, file in zip(sorted(kinds), loaded, strict=True)
        for place in file.value
        if (place.geo_id[:3] == COUNTY) == kind
    ]
    found = _find(selection, known, chosen)
    results = [
        PopulationPlace(
            geo_id=place.geo_id,
            geography=place.name,
            base_2020=place.base,
            observations=[_observation(year, place.years[year]) for year in asked],
        )
        for place in found
        if (place.years[asked[0]]["population"] or 0) >= min_population
    ]
    total = len(results)
    if rank_by:
        results = _rank(results, rank_by, lowest)[:keep]
    if not results:
        raise NotFound("No place meets those conditions.")
    if len(results) * len(asked) > MAX_OBSERVATIONS:
        raise InvalidInput(
            f"That is more than {MAX_OBSERVATIONS} place-years. Ask for fewer places "
            "or years, or use rank_by to get the first ones only."
        )
    warnings = await _warnings(results, asked, chosen, vintage, kinds)
    warnings += ranking_warnings(rank_by, kinds, min_population)
    sources = ["state and national", "county"]
    return PopulationResult(
        vintage=chosen,
        places=results,
        total_places=total,
        warnings=warnings,
        citations=[
            f"U.S. Census Bureau, Population Division, Vintage {chosen} population "
            f"estimates and components of change ({file.url.rsplit('/', 1)[1]}), "
            f"{file.url}, retrieved {file.retrieved_at:%Y-%m-%d}."
            for file in loaded
        ],
        provenance=[
            file.provenance(f"census-population-{sources[kind].replace(' ', '-')}")
            for kind, file in zip(sorted(kinds), loaded, strict=True)
        ],
    )


def _rank(
    places: list[PopulationPlace], rank_by: RankBy, lowest: bool
) -> list[PopulationPlace]:
    valued = [
        (getattr(place.observations[0], rank_by), place.geo_id, place)
        for place in places
    ]
    sign = 1 if lowest else -1
    ordered = sorted(
        (entry for entry in valued if entry[0] is not None),
        key=lambda entry: (sign * entry[0], entry[1]),
    )
    return [place for _, _, place in ordered]


def static_warnings(years: list[int]) -> list[str]:
    if FIRST_YEAR not in years:
        return []
    return [
        (
            "Births, deaths, migration and change for 2020 cover April 1 to July 1, 2020 "
            "only, not a full year."
        )
    ]


def ranking_warnings(
    rank_by: RankBy | None, kinds: set[bool], min_population: int
) -> list[str]:
    if rank_by != "percent_change" or True not in kinds:
        return []
    if min_population >= LARGE_COUNTY:
        return []
    return [
        (
            "In very small counties a few people are a large percent, so they fill both ends "
            "of this ranking. Census's own percent rankings leave out counties under "
            f"{LARGE_COUNTY:,} people: use min_population={LARGE_COUNTY}."
        )
    ]


async def _warnings(
    places: list[PopulationPlace],
    years: list[int],
    chosen: int,
    asked_vintage: int | None,
    kinds: set[bool],
) -> list[str]:
    warnings = []
    newest = min([await _latest(kind) for kind in kinds])
    if chosen < newest:
        warnings.append(
            f"Vintage {chosen} is superseded. Vintage {newest} revised these years; "
            "use this one only to say what was published then."
        )
    elif asked_vintage is None and True in kinds:
        states = await _latest(False)
        if states > chosen:
            warnings.append(
                f"County estimates stop at Vintage {chosen}, so every figure here is "
                f"from it. States and the nation already have Vintage {states}: do not "
                "mix the two in one comparison."
            )
    warnings += static_warnings(years)
    if any(place.geo_id == PUERTO_RICO for place in places):
        warnings.append(PUERTO_RICO_WARNING)
    if any(place.geo_id.startswith(CONNECTICUT_COUNTY) for place in places):
        warnings.append(CONNECTICUT_WARNING)
    return warnings
