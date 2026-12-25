from fastmcp.tools import tool

from unitedstats.answer_check.compare import compare
from unitedstats.answer_check.schemas import (
    AnswerCheck,
    CitedFigure,
    Note,
    Problem,
    Reader,
    ReadSeries,
    Wanted,
)
from unitedstats.bls.checks import read_series as read_bls
from unitedstats.cdc.checks import read_series as read_cdc
from unitedstats.census.checks import read_series as read_census
from unitedstats.core.errors import InvalidInput, UpstreamError, UpstreamUnavailable
from unitedstats.dhs.checks import read_series as read_dhs
from unitedstats.ers.checks import read_series as read_ers
from unitedstats.fdic.checks import read_series as read_fdic
from unitedstats.fema.checks import read_series as read_fema
from unitedstats.fhfa.checks import read_series as read_fhfa
from unitedstats.frb.checks import read_series as read_frb
from unitedstats.irs.checks import read_series as read_irs
from unitedstats.noaa.checks import read_series as read_noaa
from unitedstats.nyfed.checks import read_series as read_nyfed
from unitedstats.treasury.checks import read_series as read_treasury
from unitedstats.usaspending.checks import read_series as read_usaspending

MAX_FIGURES = 20

# CitedFigure.source -> function that reads that agency's series again.
READERS: dict[str, Reader] = {
    "bls": read_bls,
    "census": read_census,
    "nyfed": read_nyfed,
    "treasury": read_treasury,
    "fhfa": read_fhfa,
    "frb": read_frb,
    "noaa": read_noaa,
    "cdc": read_cdc,
    "dhs": read_dhs,
    "fema": read_fema,
    "fdic": read_fdic,
    "irs": read_irs,
    "usaspending": read_usaspending,
    "ers": read_ers,
}


@tool(annotations={"readOnlyHint": True})
async def check_answer(question: str, figures: list[CitedFigure]) -> AnswerCheck:
    """Check the figures in a draft answer against the agency before replying.

    Call it once, with the user's question and every figure the answer will report.
    It reads each series again and reports what is wrong, with a fix: a value that
    differs, a missed scale (thousands), the wrong unit, sign or seasonal adjustment,
    a series for another place, a wrong margin of error, a newer period, and a figure
    that is not published. It covers every agency on this server. Correct the
    problems, add what the notes ask for, check in matched that each series is the one
    asked about, and do not call a figure in not_checked verified.
    Keywords: verify, fact-check, validate numbers, wrong or outdated figure.
    """
    if not 1 <= len(figures) <= MAX_FIGURES:
        raise InvalidInput(f"Give 1 to {MAX_FIGURES} figures.")
    result = AnswerCheck(
        problems=[], confirmed=[], matched=[], not_checked=[], notes=[], provenance=[]
    )

    by_source: dict[str, list[tuple[int, CitedFigure, str]]] = {}
    for index, figure in enumerate(figures):
        source = figure.source.strip().lower()
        if source in READERS and figure.series_id:
            by_source.setdefault(source, []).append((index, figure, figure.series_id))
        else:
            why = (
                "No series_id was given."
                if source in READERS
                else f"This server cannot re-read {figure.source!r} figures. "
                f"Sources it can: {', '.join(READERS)}."
            )
            result.not_checked.append(Note(figure=index, note=why))

    read: dict[int, ReadSeries] = {}
    for source, group in by_source.items():
        wanted: dict[str, Wanted] = {}
        for _, figure, series_id in group:
            known = wanted.get(series_id, Wanted(set(), False))
            # Without a measure, the figure is also compared with the changes.
            wanted[series_id] = Wanted(
                known.periods | {figure.period},
                known.changes or figure.measure != "level",
            )
        try:
            reading = await READERS[source](wanted)
        except (UpstreamError, UpstreamUnavailable) as exc:
            result.not_checked += [
                Note(figure=index, note=str(exc)) for index, _, _ in group
            ]
            continue
        result.provenance += reading.provenance
        for index, figure, series_id in group:
            if series_id in reading.unavailable:
                why = reading.unavailable[series_id]
                result.not_checked.append(Note(figure=index, note=why))
            elif series_id in reading.errors:
                result.problems.append(
                    Problem(
                        figure=index,
                        check="series",
                        problem=reading.errors[series_id],
                        fix="Check the source, the series_id and the period.",
                    )
                )
            else:
                read[index] = reading.series[series_id]

    # Only now, because a figure may be there to compare with another agency's.
    for index, series in read.items():
        figure = figures[index]
        verdict = compare(
            index,
            figure,
            series,
            question,
            {figures[i].period for i, other in read.items() if other is series},
            [other for other in read.values() if other is not series],
        )
        if verdict.not_checked:
            result.not_checked.append(Note(figure=index, note=verdict.not_checked))
            continue
        result.problems += verdict.problems
        result.notes += verdict.notes
        if not verdict.problems:
            result.confirmed.append(index)
            result.matched.append(Note(figure=index, note=verdict.matched))
    result.problems.sort(key=lambda p: p.figure)
    result.not_checked.sort(key=lambda n: n.figure)
    result.notes.sort(key=lambda n: n.figure)
    result.confirmed.sort()
    result.matched.sort(key=lambda n: n.figure)
    return result
