"""Reads the survey's figures again for check_answer."""

from functools import partial
from typing import get_args

from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.bjs import victims
from unitedstats.bjs.constants import (
    FIRST_EDITION,
    LAST_EARLIER,
    NEWEST,
    Characteristic,
    Measure,
)
from unitedstats.bjs.files import Figure, load, provenance
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance
from unitedstats.core.shared import together

FORM = (
    "'redesigned/rate/Robbery' (2024 and 2025), 'victimization/rate/Robbery' (up to "
    "2024), 'violent-crime/all' or 'victimization-by/age/Total violent crime/18-24'"
)
CHANGES = (
    "Say that this figure rose or fell only if change_since in the tool's result says "
    "significant."
)
ENDED = (
    f" {LAST_EARLIER} is the last year of this survey. BJS has preliminary figures for "
    f"{NEWEST} from its redesigned one, and says that the two are not comparable."
)
COUNTED = {"all": "total", "reported": "reported"}
Read = tuple[ReadSeries, list[Provenance]]


def _series(figures: dict[int, Figure], units: str, title: str) -> ReadSeries:
    return ReadSeries(
        {
            str(year): ReadObservation(
                figure.value, margin_of_error=victims.margin(figure, units)
            )
            for year, figure in sorted(figures.items())
        },
        units=units,
        place="United States",
        title=title,
        margin_level=95,
        note=CHANGES + ENDED,
    )


def _reports(wanted: Wanted, span: int) -> list[int]:
    """The reports up to 2024 that hold the years cited. Each covers `span` years."""
    years = {LAST_EARLIER}
    for period in wanted.periods:
        year = int(period[:4]) if period[:4].isdigit() else LAST_EARLIER
        if year > LAST_EARLIER:
            raise InvalidInput(
                f"The series up to {LAST_EARLIER} ended with the survey's earlier "
                "questionnaire. Write figures for 2025 as 'redesigned/rate/Robbery'."
            )
        # The year before too, for a change.
        for needed in (year, year - 1):
            if needed <= LAST_EARLIER - span:
                years.add(min(LAST_EARLIER, max(FIRST_EDITION, needed)))
    return sorted(years)


async def _kind(redesigned: bool, name: str, crime: str, wanted: Wanted) -> Read:
    measure: Measure = pick(name, get_args(Measure), "measure")  # type: ignore[assignment]
    newest = NEWEST if redesigned else LAST_EARLIER
    label = pick(crime, victims.available(newest, measure), "kind of crime")
    span = 2 if measure == "percent_reported" else 5
    years = [newest] if redesigned else _reports(wanted, span)
    reports = await together([partial(load, year) for year in years])
    figures: dict[int, Figure] = {}
    # The newest report goes last, so that its figures stay.
    for report in reports:
        found = victims.by_crime(report, [label], measure)
        figures |= {key.year: figure for key, figure in found.items()}
    series = _series(figures, victims.unit(label, measure), label)
    if redesigned:
        now = series.observations[str(newest)]
        series.observations[str(newest)] = now._replace(preliminary=True)
        series = series._replace(note=CHANGES)
    return series, [provenance(report) for report in reports]


async def _trend(name: str) -> Read:
    counted = COUNTED[pick(name, COUNTED, "count of violent crime")]
    report, table = await victims.load_trend()
    figures = {k.year: f for k, f in table.figures.items() if k.label == counted}
    title = "Violent crime"
    if counted == "reported":
        title += " reported to police"
    return _series(figures, victims.PER_PERSON, title), [provenance(report)]


async def _group(rest: str, wanted: Wanted) -> Read:
    # The kinds of crime in this table have no slash, and a group can have one.
    name, crime, group = split_id(rest, 3, FORM)
    by: Characteristic = pick(name, get_args(Characteristic), "characteristic")  # type: ignore[assignment]
    reports = await together([partial(load, year) for year in _reports(wanted, 2)])
    figures: dict[int, Figure] = {}
    column = label = ""
    for report in reports:
        found = victims.by_group(report, by)
        column = pick(crime, dict.fromkeys(k.column for k in found), "kind of crime")
        label = pick(
            victims.plain(group), dict.fromkeys(k.label for k in found), "group"
        )
        figures |= {
            key.year: figure
            for key, figure in found.items()
            if (key.column, key.label) == (column, label)
        }
    series = _series(figures, victims.unit(column), f"{column}, {label}")
    return series, [provenance(report) for report in reports]


async def _read(series_id: str, wanted: Wanted) -> Read:
    kind, rest = split_id(series_id, 2, FORM)
    if kind == "violent-crime":
        return await _trend(rest)
    if kind == "victimization-by":
        return await _group(rest, wanted)
    if kind not in ("redesigned", "victimization"):
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {FORM}.")
    measure, crime = split_id(rest, 2, FORM)
    return await _kind(kind == "redesigned", measure, crime, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
