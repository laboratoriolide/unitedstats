"""Reads NAEP scores and their changes again for check_answer."""

from typing import get_args

from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.nces import client, scores
from unitedstats.nces.constants import STATISTICS, Grade, Measure, Subject

FORM = (
    "'scores/reading/4/average_score/Texas' or "
    "'change/reading/4/average_score/2019/Texas'"
)
Read = tuple[ReadSeries, list[Provenance]]
MAX_CHANGES = 5


async def _scores(
    subject: Subject, grade: Grade, measure: Measure, place: str, wanted: Wanted
) -> Read:
    samples = await client.samples_of(subject, grade)
    reply = await client.fetch_cells(
        subject, grade, measure, [place], ",".join(samples)
    )
    observations: dict[str, ReadObservation] = {}
    # The version with accommodations comes last, and stays.
    for cell in sorted(reply.rows, key=lambda c: (c.year, c.accommodations)):
        if not cell.no_data:
            notes = (cell.note,) if cell.note else ()
            observations[str(cell.year)] = ReadObservation(cell.value, footnotes=notes)
    if wanted.changes:
        # The year before has no test, so a change cannot be measured from it.
        hint = (
            "NAEP is not given every year. To check a change, use the series_id "
            f"'change/{subject}/{grade}/{measure}/YEAR/{place}', with the first year"
        )
        for period in wanted.periods & observations.keys():
            before = str(int(period) - 1)
            observations.setdefault(before, ReadObservation(None, footnotes=(hint,)))
    series = ReadSeries(
        observations,
        units=scores.units_of(subject, grade, measure),
        place=place,
        note=None if measure == "average_score" else scores.LEVELS_WARNING,
    )
    return series, [reply.provenance]


async def _changes(
    subject: Subject,
    grade: Grade,
    measure: Measure,
    first: str,
    place: str,
    wanted: Wanted,
) -> Read:
    if not first.isdecimal():
        raise InvalidInput(f"{first!r} is not a year. Write the series as {FORM}.")
    samples = await client.samples_of(subject, grade)
    years = {scores.year_of(sample) for sample in samples}
    asked = {int(p) for p in wanted.periods if p.isdecimal()} & years
    if len(asked) > MAX_CHANGES:
        raise InvalidInput(f"Give up to {MAX_CHANGES} years for each first year.")
    observations: dict[str, ReadObservation] = {}
    notes, provenance = [], []
    # The newest too, so that an older one is noticed.
    for year in sorted(asked | {max(years)}):
        base, last = scores.pick_years(samples, year, int(first))
        reply = await client.fetch_changes(
            subject, grade, measure, [place], scores.both_samples(samples, base, last)
        )
        provenance.append(reply.provenance)
        test = scores.find_change(reply.rows, place, base, last)
        if test is None:
            continue
        observations[str(year)] = ReadObservation(test.difference)
        if year in asked:
            if test.alone in ("higher", "lower"):
                text = f"{year} is significantly {test.alone} than {base}."
            else:
                text = f"{year} is not significantly different from {base}: do not say "
                text += "it rose or fell."
            notes.append(f"By NCES's own test, {text}")
    units = "Points of the score's scale"
    if measure != "average_score":
        units = "Percentage points"
    series = ReadSeries(observations, units=units, place=place, note=" ".join(notes))
    return series, provenance


async def _read(series_id: str, wanted: Wanted) -> Read:
    kind, subject, grade, measure, place = split_id(series_id, 5, FORM)
    if kind not in ("scores", "change"):
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {FORM}.")
    subjects: dict[str, Subject] = {s: s for s in get_args(Subject)}
    grades: dict[str, Grade] = {str(g): g for g in get_args(Grade)}
    measures: dict[str, Measure] = {m: m for m in STATISTICS}
    chosen = (
        subjects[pick(subject, subjects, "subject")],
        grades[pick(grade, grades, "grade")],
        measures[pick(measure, measures, "measure")],
    )
    first = ""
    if kind == "change":
        first, place = split_id(place, 2, FORM)
    name = scores.check_places([place], chosen[1])[0]
    if kind == "change":
        return await _changes(*chosen, first, name, wanted)
    return await _scores(*chosen, name, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
