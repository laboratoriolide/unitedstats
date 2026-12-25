"""NAEP scores over the years, and the states side by side."""

from functools import partial
from typing import Any

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.core.shared import together
from unitedstats.nces.client import (
    Cell,
    Comparison,
    Reply,
    fetch_cells,
    fetch_changes,
    fetch_differences,
    samples_of,
)
from unitedstats.nces.constants import (
    AGENCY,
    MAX_PLACES,
    NATION,
    OTHER_NAMES,
    PAGE,
    PLACES,
    PUBLIC,
    SCALES,
    STATES,
    Grade,
    Measure,
    Subject,
)
from unitedstats.nces.schemas import (
    Change,
    Score,
    ScoresResult,
    StateRow,
    StatesResult,
)

TEST_WARNING = (
    "These are samples of students. Say that a figure rose, fell or differs only where "
    "`verdict` says higher or lower."
)
SCALE_WARNING = (
    "Each subject and grade has a scale of its own. Do not compare scores between "
    "reading and mathematics, or between grades."
)
LEVELS_WARNING = (
    "NAEP Proficient is a high standard, not being at grade level. NCES says to use the "
    "achievement levels with caution."
)
REVISED_WARNING = (
    "NCES can correct past results, and asks not to keep them in databases: fetch them "
    "again before using them later."
)
NO_ACCOMMODATIONS = (
    "Where `accommodations` is false, students with disabilities or learning English got "
    "no accommodations. From 1996 to 2000 some years have both versions: do not mix them."
)
ORDER_WARNING = (
    "The order is by value. To say that one state is above another, call again with "
    "`compare_with` set to one of them."
)
PUBLIC_WARNING = (
    f"Figures of states are for public schools. '{NATION}' includes private schools, so "
    f"set states against '{PUBLIC}'."
)


def check_place(name: str) -> str:
    """'TX' or 'texas' -> 'Texas'."""
    key = name.strip().casefold()
    if key in OTHER_NAMES:
        return OTHER_NAMES[key]
    for place, code in PLACES.items():
        if key in (place.casefold(), code.casefold()):
            return place
    raise InvalidInput(
        f"{name!r} is not a place with NAEP results here. Use a state, '{NATION}', "
        f"'{PUBLIC}', 'DoDEA' or 'Puerto Rico'. School districts are not covered."
    )


def units_of(subject: Subject, grade: Grade, measure: Measure) -> str:
    if measure == "average_score":
        return f"Average score on a scale from 0 to {SCALES[subject, grade].top}"
    return "Percent of students"


def year_of(sample: str) -> int:
    return int(sample[:4])


def pick_years(
    samples: tuple[str, ...], end_year: int | None, compare_year: int | None
) -> tuple[int, int]:
    """The two years a change is measured between: by default the last two tests."""
    years = sorted({year_of(sample) for sample in samples})
    listed = ", ".join(map(str, years))
    until = [year for year in years if end_year is None or year <= end_year]
    if not until:
        raise InvalidInput(f"There was no such test by {end_year}. It has: {listed}.")
    if compare_year is None:
        return until[max(0, len(until) - 2)], until[-1]
    if compare_year not in years:
        raise InvalidInput(
            f"There was no such test in {compare_year}. It has: {listed}."
        )
    if compare_year >= until[-1]:
        raise InvalidInput(
            f"The year to compare with has to be before {until[-1]}, the last one here."
        )
    return compare_year, until[-1]


def both_samples(samples: tuple[str, ...], *years: int) -> str:
    return ",".join(s for s in samples if year_of(s) in years)


def find_change(
    tests: list[Comparison], place: str, first: int, last: int
) -> Comparison | None:
    """The last year against the first, with accommodations where a year has both."""
    found = [
        t for t in tests if (t.place, t.other_year, t.year) == (place, first, last)
    ]
    return max(found, key=lambda test: test.samples, default=None)


def cite(subject: Subject, years: list[int], reply: Reply[Any]) -> str:
    named = (
        str(years[0])
        if len(set(years)) == 1
        else f"various years, {min(years)}-{max(years)}"
    )
    return (
        f"{AGENCY}, {named} {subject.capitalize()} Assessment, {PAGE}, retrieved "
        f"{reply.provenance.queried_at:%Y-%m-%d}."
    )


def _published(value: float) -> int:
    """NCES rounds a half up."""
    return int(value + 0.5)


def _score(cell: Cell) -> Score:
    return Score(
        place=cell.place,
        year=cell.year,
        value=None if cell.value is None else round(cell.value, 2),
        published_as=None if cell.value is None else _published(cell.value),
        standard_error=cell.standard_error and round(cell.standard_error, 2),
        accommodations=cell.accommodations,
        note=cell.note,
    )


def check_places(places: list[str] | None, grade: Grade) -> list[str]:
    names = list(dict.fromkeys(check_place(place) for place in places or [NATION]))
    if len(names) > MAX_PLACES:
        raise InvalidInput(
            f"Give up to {MAX_PLACES} places. nces_compare_states has every state in "
            "one call."
        )
    if grade == 12 and not {NATION, PUBLIC}.issuperset(names):
        raise InvalidInput(
            "Grade 12 is covered for the nation only: states took part in 2009 and "
            "2013, and not all. Use grade 4 or 8 for a state."
        )
    return names


async def get_scores(
    subject: Subject,
    grade: Grade,
    places: list[str] | None = None,
    measure: Measure = "average_score",
    start_year: int | None = None,
    end_year: int | None = None,
    compare_year: int | None = None,
) -> ScoresResult:
    names = check_places(places, grade)
    if start_year and end_year and start_year > end_year:
        raise InvalidInput(f"{start_year} is after {end_year}.")
    samples = await samples_of(subject, grade)
    first, last = pick_years(samples, end_year, compare_year)
    # One place at a time, since the service is slow with many figures at once.
    replies = await together(
        [
            partial(fetch_cells, subject, grade, measure, [name], ",".join(samples))
            for name in names
        ]
    )
    rows, no_data = [], []
    for name, reply in zip(names, replies, strict=True):
        inside = [
            cell
            for cell in reply.rows
            if (start_year or 0) <= cell.year <= (end_year or 9999)
        ]
        with_data = [cell for cell in inside if not cell.no_data]
        with_data.sort(key=lambda c: (c.year, c.accommodations), reverse=True)
        rows += [_score(cell) for cell in with_data]
        lacking = {c.year for c in inside} - {c.year for c in with_data}
        if lacking:
            no_data.append(f"{name}: {', '.join(map(str, sorted(lacking)))}")
    if not rows:
        years = ", ".join(map(str, sorted({year_of(s) for s in samples})))
        raise NotFound(
            f"NCES has no {subject} results in grade {grade} for {', '.join(names)} in "
            f"those years. The tests were in {years}, and not every place took part."
        )
    changes = []
    if first < last:
        tests = await fetch_changes(
            subject, grade, measure, names, both_samples(samples, first, last)
        )
        for name in names:
            if test := find_change(tests.rows, name, first, last):
                changes.append(
                    Change(
                        place=name,
                        from_year=first,
                        to_year=last,
                        change=round(test.difference, 2),
                        verdict=test.alone,
                        p_value=round(test.p_value, 4),
                    )
                )
    warnings = [TEST_WARNING]
    warnings.append(SCALE_WARNING if measure == "average_score" else LEVELS_WARNING)
    if any(not row.accommodations for row in rows):
        warnings.append(NO_ACCOMMODATIONS)
    if set(names) - {NATION, PUBLIC}:
        warnings.append(PUBLIC_WARNING)
    if "Puerto Rico" in names:
        warnings.append("Puerto Rico takes the mathematics test in Spanish.")
    warnings.append(REVISED_WARNING)
    return ScoresResult(
        subject=subject,
        grade=grade,
        measure=measure,
        units=units_of(subject, grade, measure),
        rows=rows,
        changes=changes,
        no_data=no_data,
        citation=cite(subject, [row.year for row in rows], replies[0]),
        warnings=warnings,
        provenance=replies[0].provenance,
    )


def state_sample(samples: tuple[str, ...], year: int) -> str:
    """The version of a year that has the states: with accommodations, but for 1996."""
    found = [s for s in samples if year_of(s) == year]
    if not found:
        years = ", ".join(map(str, sorted({year_of(s) for s in samples})))
        raise InvalidInput(f"There was no such test in {year}. It has: {years}.")
    return found[0] if year == 1996 else found[-1]


def check_other(compare_with: str | None) -> str:
    other = PUBLIC if compare_with is None else check_place(compare_with)
    if other == NATION:
        return PUBLIC
    if other != PUBLIC and other not in STATES:
        raise InvalidInput(f"Compare with a state or with '{PUBLIC}', not {other}.")
    return other


async def compare_states(
    subject: Subject,
    grade: Grade,
    measure: Measure = "average_score",
    year: int | None = None,
    compare_with: str | None = None,
    change_since: int | None = None,
) -> StatesResult:
    if grade == 12:
        raise InvalidInput("States are compared in grades 4 and 8 only.")
    other = check_other(compare_with)
    samples = await samples_of(subject, grade)
    sample = state_sample(samples, year or year_of(samples[-1]))
    year = year_of(sample)
    everyone = [PUBLIC, *STATES]
    cells = await fetch_cells(subject, grade, measure, everyone, sample)
    values = {c.place: c for c in cells.rows if c.value is not None}
    if not values.keys() & STATES.keys():
        raise NotFound(
            f"States did not take the {subject} test of grade {grade} in {year}. "
            "nces_get_test_scores has the nation."
        )
    if other not in values:
        raise NotFound(f"NCES has no published figure for {other} in {year}.")
    # NCES corrects for the number of pairs when it sets one state against the others,
    # and not when it sets a state against the nation. So the nation stays out of the
    # first request, which would count it as one more pair.
    against = everyone if other == PUBLIC else list(STATES)
    tests = await fetch_differences(subject, grade, measure, against, sample)
    differences = {t.place: t for t in tests.rows if t.other_place == other}
    changes: dict[str, Comparison] = {}
    if change_since is not None:
        first, last = pick_years(samples, year, change_since)
        moved = await fetch_changes(
            subject, grade, measure, everyone, both_samples(samples, first, last)
        )
        for place in everyone:
            if test := find_change(moved.rows, place, first, last):
                changes[place] = test
    rows = []
    for place, cell in values.items():
        assert cell.value is not None
        test, change = differences.get(place), changes.get(place)
        verdict = test and (test.alone if other == PUBLIC else test.among_all)
        rows.append(
            StateRow(
                place=place,
                value=round(cell.value, 2),
                published_as=_published(cell.value),
                standard_error=cell.standard_error and round(cell.standard_error, 2),
                difference=test and round(test.difference, 2),
                verdict=verdict,
                change=change and round(change.difference, 2),
                change_verdict=change and change.alone,
            )
        )
    rows.sort(key=lambda row: -values[row.place].value)  # type: ignore[operator]
    verdicts = [row.verdict for row in rows if row.place != PUBLIC]
    warnings = [
        TEST_WARNING,
        ORDER_WARNING,
        SCALE_WARNING if measure == "average_score" else LEVELS_WARNING,
        f"All figures are for public schools, and so is '{PUBLIC}'.",
    ]
    if sample.endswith("R2") or (change_since and change_since < 1998):
        warnings.append(NO_ACCOMMODATIONS)
    return StatesResult(
        subject=subject,
        grade=grade,
        measure=measure,
        units=units_of(subject, grade, measure),
        year=year,
        compared_with=other,
        change_since=change_since,
        rows=rows,
        higher=verdicts.count("higher"),
        lower=verdicts.count("lower"),
        not_different=verdicts.count("not significantly different"),
        no_data=[
            f"{place}: {cell.note}"
            for place in everyone
            for cell in cells.rows
            if cell.place == place and cell.value is None
        ],
        citation=cite(subject, [year], cells),
        warnings=[*warnings, REVISED_WARNING],
        provenance=cells.provenance,
    )
