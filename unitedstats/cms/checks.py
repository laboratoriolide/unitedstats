"""Reads CMS's figures again for check_answer."""

from typing import Literal

from unitedstats.answer_check.reading import pick, read_each, split_id
from unitedstats.answer_check.schemas import (
    Reading,
    ReadObservation,
    ReadSeries,
    Wanted,
)
from unitedstats.cms import medicaid, medicare
from unitedstats.cms.client import (
    MEDICAID,
    MEDICARE,
    load_medicaid,
    medicaid_provenance,
)
from unitedstats.core.errors import InvalidInput
from unitedstats.core.models import Provenance

FORM = "'medicare/beneficiaries/Texas' or 'medicaid-updated/total/Texas'"
KINDS: dict[str, Literal["preliminary", "updated"]] = {
    "medicaid-preliminary": "preliminary",
    "medicaid-updated": "updated",
}
SHARE = "medicare_advantage_percent"
Read = tuple[ReadSeries, list[Provenance]]


async def _medicare(name: str, place: str) -> Read:
    measure = pick(name, (*MEDICARE, SHARE), "Medicare measure")
    rows, provenance = await medicare.whole_series(place)
    observations = {
        row.period: ReadObservation(
            value,
            footnotes=() if value is not None else ("CMS hides counts of 10 or less.",),
        )
        for row in rows
        for value in [getattr(row, measure)]
    }
    share = measure == SHARE
    series = ReadSeries(
        observations,
        units="Percent" if share else "People",
        place=rows[0].place,
        # CMS's figure of a year is the average of its months.
        yearly="unknown" if share else "average",
    )
    return series, provenance


async def _medicaid(kind: str, name: str, place: str, wanted: Wanted) -> Read:
    measure = pick(name, MEDICAID, "Medicaid measure")
    names = medicaid.resolve([place])
    if len(names) > 1:
        raise InvalidInput(f"Give one place, not {place!r}.")
    report = KINDS[kind]
    file = await load_medicaid()
    months = file.places[names[0]]
    observations = {}
    for month, reports in months.items():
        if count := reports.get(report):
            lacking = count.lacking.get(measure)
            without = (f"Without {', '.join(lacking)}.",) if lacking else ()
            observations[month] = ReadObservation(
                count.figures[measure],
                preliminary=report == "preliminary",
                footnotes=(*count.notes, *without),
            )
    # Each report is a series of its own, so that no change is taken between the two.
    early = sorted((wanted.periods & set(months)) - set(observations))
    if early:
        other = next(k for k, r in KINDS.items() if r != report)
        raise InvalidInput(
            f"{early[-1]} has no {report} report. Cite '{other}/{measure}/{names[0]}'."
        )
    series = ReadSeries(
        observations,
        units="People",
        place=names[0],
        yearly="unknown",
        note=f"This is the {report} report. Say so, and do not compare it with a "
        "month of the other kind.",
    )
    return series, [medicaid_provenance(file)]


async def _read(series_id: str, wanted: Wanted) -> Read:
    kind, measure, place = split_id(series_id, 3, FORM)
    kind = kind.lower()
    if kind == "medicare":
        return await _medicare(measure, place)
    if kind == "medicaid":
        raise InvalidInput(
            "Write which report the figure is from: medicaid-preliminary or "
            "medicaid-updated, as in the `report` field."
        )
    if kind not in KINDS:
        raise InvalidInput(f"{series_id!r} is not a series_id. Write it as {FORM}.")
    return await _medicaid(kind, measure, place, wanted)


async def read_series(wanted: dict[str, Wanted]) -> Reading:
    return await read_each(wanted, _read)
