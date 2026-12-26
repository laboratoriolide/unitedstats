"""The air quality index (AQI) of counties and metro areas, by year, and rankings."""

from typing import Literal

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.epa import constants
from unitedstats.epa.constants import (
    CATEGORIES,
    CITED_PAGE,
    FIRST_YEAR,
    PM25_YEAR,
    POLLUTANTS,
    STATISTICS,
    Level,
)
from unitedstats.epa.files import (
    Area,
    Listing,
    YearFile,
    load_list,
    load_years,
    provenance,
    years_between,
)
from unitedstats.epa.places import Wanted, matches, plain, read_place, state_named
from unitedstats.epa.schemas import (
    AirQualityRanking,
    AirQualityResult,
    AirQualityRow,
    RankedRow,
)

Measure = Literal["days_over_100", "median_aqi", "max_aqi", "percent_good"]
Order = Literal["worst", "best"]

MEANING = (
    "The index of a day is the highest among all monitors and pollutants of the place. "
    "It is not an average of the air its residents breathe, and a place with more "
    "monitors has more chances of a high reading."
)
OUT_OF = (
    "Days with an index differ between places and years. Compare percent_good, or days "
    "over 100 only between years with about as many days."
)
STANDARD = (
    "EPA applies today's index to every year (since May 2024 a day over 9.0 micrograms "
    "of PM2.5 is no longer good), so figures differ from those published at the time."
)
WEB_TOOL = (
    "EPA's AirData web tool leaves out days with incomplete readings, so its counts of "
    "days can differ from this file's."
)
FEW_PM25 = (
    f"The network of PM2.5 monitors was set up from 1999 to {PM25_YEAR}. Until then the "
    "index rests mostly on other pollutants: do not compare those years with later ones "
    "as if the same had been measured."
)
OFF_SCALE = (
    "The index is defined up to 500. Higher values here are EPA's, from extreme "
    "readings, such as those of a dust storm: say 'over 500'."
)
NOT_EPA = (
    "EPA does not rank places by air quality. This order was made here from its "
    "figures: say so. A place that monitors few pollutants can look cleaner than it is."
)
# A place needs this share of the days of the place that has most.
ENOUGH_DAYS = 0.75


def days_over_100(area: Area) -> int:
    return sum(area.numbers[c] for c in list(CATEGORIES)[2:])


def percent_good(area: Area) -> float:
    return round(100 * area.numbers["good_days"] / area.numbers["days_with_aqi"], 1)


def value_of(area: Area, measure: str) -> float:
    if measure == "days_over_100":
        return days_over_100(area)
    return percent_good(area) if measure == "percent_good" else area.numbers[measure]


def _row(area: Area, level: Level, year: int) -> AirQualityRow:
    return AirQualityRow(
        place=area.label,
        level=level,
        cbsa_code=area.code,
        year=year,
        **{key: area.numbers[key] for key in CATEGORIES | STATISTICS},
        days_over_100=days_over_100(area),
        percent_good=percent_good(area),
        main_pollutant_days={p: area.numbers[p] for p in POLLUTANTS if area.numbers[p]},
    )


def find(wanted: Wanted, areas: list[Area]) -> list[Area]:
    found = [
        a for a in areas if matches(wanted, wanted.level, a.name, a.states, a.code)
    ]
    # "Lafayette" is the first city of one metro area and part of the name of another.
    first = [a for a in found if f"{plain(a.name)} ".startswith(f"{wanted.key} ")]
    return first or found


def _absent(wanted: Wanted, files: dict[int, YearFile]) -> NotFound:
    kind = "county" if wanted.level == "county" else "metro area"
    known = {
        a.label for f in files.values() for a in f.areas if wanted.state in a.states
    }
    others = sorted(known)[:40]
    return NotFound(
        f"EPA's files have no {kind} {wanted.text!r} for those years. If the name is "
        "right, no monitor reported from it, which does not mean that its air was "
        "clean. A county needs the word County, as in 'Harris County, Texas'."
        + (f" Those of {wanted.state}: {'; '.join(others)}." if others else "")
    )


def find_in_years(
    wanted: Wanted, files: dict[int, YearFile]
) -> tuple[dict[int, Area], list[int]]:
    """The place in each year, and the years without it."""
    by_year = {year: find(wanted, file.areas) for year, file in files.items()}
    labels = sorted({area.label for found in by_year.values() for area in found})
    if not labels:
        raise _absent(wanted, files)
    if len(labels) > 1:
        raise InvalidInput(
            f"{wanted.text!r} can be {'; '.join(labels[:15])}. Add the state, or write "
            "the whole name."
        )
    found = {year: areas[0] for year, areas in by_year.items() if areas}
    return found, [year for year in files if year not in found]


def _incomplete(listing: Listing, years: list[int]) -> list[str]:
    return [
        f"{year} is not complete: EPA's file is of {listing.dates[year]}, and states "
        "had until May 1 of the next year to certify their data. Do not compare its days "
        "with those of a full year."
        for year in years
        if not listing.is_complete(year)
    ]


def _cite(level: Level, years: list[int], as_of: str, file: YearFile) -> str:
    title = "County" if level == "county" else "CBSA"
    span = f"{min(years)}" + (f"-{max(years)}" if len(years) > 1 else "")
    return (
        "US Environmental Protection Agency. Air Quality System Data Mart [internet "
        f"database], AQI by {title}, {span}, file of {as_of}, available via "
        f"{CITED_PAGE}. Accessed {file.download.retrieved_at:%B %d, %Y}."
    )


def _about_values(rows: list[AirQualityRow]) -> list[str]:
    warnings = []
    if any(row.year < PM25_YEAR for row in rows):
        warnings.append(FEW_PM25)
    if any(row.max_aqi > 500 for row in rows):
        warnings.append(OFF_SCALE)
    return warnings


async def get_air_quality(
    places: list[str], start_year: int | None = None, end_year: int | None = None
) -> AirQualityResult:
    if not places:
        raise InvalidInput("Give at least one county or metro area.")
    if start_year and end_year and start_year > end_year:
        raise InvalidInput("start_year is after end_year.")
    asked = list(dict.fromkeys(read_place(place) for place in places))
    levels: list[Level] = list(dict.fromkeys(wanted.level for wanted in asked))
    listing = await load_list(levels[0])
    last = end_year or (max(listing.dates) if start_year else listing.newest_complete)
    count = constants.DEFAULT_YEARS if len(asked) <= constants.FEW_PLACES else 1
    years = years_between(listing, start_year or last - count + 1, last)
    if len(years) * len(asked) > constants.MAX_ROWS:
        raise InvalidInput(
            f"That is {len(years) * len(asked)} rows, and the limit is "
            f"{constants.MAX_ROWS}. Ask for fewer places or years."
        )
    files = {level: await load_years(level, years) for level in levels}

    rows, warnings = [], []
    for wanted in asked:
        found, without = find_in_years(wanted, files[wanted.level])
        group = [_row(area, wanted.level, year) for year, area in found.items()]
        rows += group
        if without:
            warnings.append(
                f"No monitor reported from {group[0].place} in "
                f"{', '.join(map(str, sorted(without)))}."
            )
        most = max(row.days_with_aqi for row in group)
        few = [
            f"{row.year} ({row.days_with_aqi})"
            for row in group
            if row.days_with_aqi < ENOUGH_DAYS * most and listing.is_complete(row.year)
        ]
        if few:
            warnings.append(
                f"{group[0].place} has far fewer days with an index in "
                f"{', '.join(few)} than in its fullest year ({most})."
            )
    used = sorted({row.year for row in rows})
    newest = files[rows[0].level][max(used)]
    as_of = f"{listing.dates[max(used)]}"
    return AirQualityResult(
        rows=rows,
        data_as_of=as_of,
        citation=" ".join(
            _cite(level, used, as_of, files[level][max(used)]) for level in levels
        ),
        warnings=[MEANING, OUT_OF, STANDARD, WEB_TOOL]
        + _incomplete(listing, used)
        + _about_values(rows)
        + warnings,
        provenance=provenance(newest),
    )


async def rank_air_quality(
    level: Level = "metro",
    state: str | None = None,
    year: int | None = None,
    measure: Measure = "days_over_100",
    order: Order = "worst",
    limit: int = 10,
) -> AirQualityRanking:
    if not 1 <= limit <= constants.MAX_RANKED:
        raise InvalidInput(f"limit must be from 1 to {constants.MAX_RANKED}.")
    within = state_named(state) if state else None
    listing = await load_list(level)
    chosen = year or listing.newest_complete
    if chosen not in listing.dates:
        raise NotFound(
            f"EPA has yearly air quality files for {FIRST_YEAR} to "
            f"{max(listing.dates)}, not for {chosen}."
        )
    file = (await load_years(level, [chosen]))[chosen]
    here = [a for a in file.areas if within is None or within in a.states]
    if not here:
        raise NotFound(f"EPA's file for {chosen} has no {level} of {within}.")
    # Measured against the whole file, so that one state's places cannot set the bar.
    least = ENOUGH_DAYS * max(a.numbers["days_with_aqi"] for a in file.areas)
    enough = [a for a in here if a.numbers["days_with_aqi"] >= least]
    # Only percent_good is better when higher.
    down = (order == "worst") != (measure == "percent_good")
    sign = -1 if down else 1
    ordered = sorted(enough, key=lambda a: (sign * value_of(a, measure), a.label))
    values = [value_of(area, measure) for area in ordered]
    rows = [
        RankedRow(
            rank=values.index(value_of(area, measure)) + 1,
            **_row(area, level, chosen).model_dump(),
        )
        for area in ordered[:limit]
    ]

    left_out = len(here) - len(enough)
    kind = "counties" if level == "county" else "metro areas"
    warnings = [NOT_EPA, MEANING, STANDARD, WEB_TOOL]
    warnings.append(
        f"Only {kind} with monitors are here. EPA has them in about 1,000 of some 3,100 "
        "counties, and a place without them is not one with clean air."
    )
    if left_out:
        warnings.append(
            f"{left_out} {kind} with an index on fewer than {least:.0f} days are left "
            "out, because their days cannot be compared. epa_get_air_quality has them."
        )
    more = values[limit:].count(values[limit - 1]) if len(values) > limit else 0
    if more:
        warnings.append(
            f"{more} more {kind} have the same value as the last row, so the list "
            "stops in the middle of a tie."
        )
    warnings += _incomplete(listing, [chosen]) + _about_values(list(rows))
    as_of = f"{listing.dates[chosen]}"
    return AirQualityRanking(
        rows=rows,
        places_ranked=len(ordered),
        places_left_out=left_out,
        data_as_of=as_of,
        citation=_cite(level, [chosen], as_of, file),
        warnings=warnings,
        provenance=provenance(file),
    )
