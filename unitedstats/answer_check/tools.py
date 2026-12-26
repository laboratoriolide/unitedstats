from fastmcp.tools import tool

from unitedstats.answer_check.compare import Verdict, compare
from unitedstats.answer_check.schemas import (
    AnswerCheck,
    CitedFigure,
    Note,
    Problem,
    Reader,
    ReadSeries,
    Wanted,
)
from unitedstats.bjs.checks import read_series as read_bjs
from unitedstats.bls.checks import read_series as read_bls
from unitedstats.bts.checks import read_series as read_bts
from unitedstats.cdc.checks import read_series as read_cdc
from unitedstats.census.checks import read_series as read_census
from unitedstats.cms.checks import read_series as read_cms
from unitedstats.core.errors import (
    InvalidInput,
    NotFound,
    UpstreamError,
    UpstreamUnavailable,
)
from unitedstats.dhs.checks import read_series as read_dhs
from unitedstats.epa.checks import read_series as read_epa
from unitedstats.ers.checks import read_series as read_ers
from unitedstats.fdic.checks import read_series as read_fdic
from unitedstats.fema.checks import read_series as read_fema
from unitedstats.fhfa.checks import read_series as read_fhfa
from unitedstats.fna.checks import read_series as read_fna
from unitedstats.frb.checks import read_series as read_frb
from unitedstats.hmda.checks import read_series as read_hmda
from unitedstats.irs.checks import read_series as read_irs
from unitedstats.nces.checks import read_series as read_nces
from unitedstats.ncua.checks import read_series as read_ncua
from unitedstats.noaa.checks import read_series as read_noaa
from unitedstats.nyfed.checks import read_series as read_nyfed
from unitedstats.phillyfed.checks import read_series as read_phillyfed
from unitedstats.treasury.checks import read_series as read_treasury
from unitedstats.usaspending.checks import read_series as read_usaspending
from unitedstats.usdm.checks import read_series as read_usdm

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
    "usdm": read_usdm,
    "epa": read_epa,
    "cdc": read_cdc,
    "cms": read_cms,
    "dhs": read_dhs,
    "fema": read_fema,
    "fdic": read_fdic,
    "ncua": read_ncua,
    "irs": read_irs,
    "usaspending": read_usaspending,
    "ers": read_ers,
    "fna": read_fna,
    "bts": read_bts,
    "hmda": read_hmda,
    "nces": read_nces,
    "bjs": read_bjs,
    "phillyfed": read_phillyfed,
}


async def _check_calculations(
    figures: list[CitedFigure], question: str, result: AnswerCheck
) -> dict[int, Verdict]:
    """Runs each calculation again, once. What cannot be run goes to `result`."""
    # The calculations read their inputs with READERS, so they are imported later.
    from unitedstats.calc.checks import compare_calculated, recalculate

    groups: dict[str, list[int]] = {}
    for index, figure in enumerate(figures):
        if figure.calculation:
            groups.setdefault(figure.calculation.model_dump_json(), []).append(index)
    verdicts = {}
    for group in groups.values():
        calculation = figures[group[0]].calculation
        assert calculation is not None
        try:
            found = await recalculate(calculation)
        except (UpstreamError, UpstreamUnavailable) as exc:
            result.not_checked += [Note(figure=i, note=str(exc)) for i in group]
            continue
        except (InvalidInput, NotFound) as exc:
            result.problems += [
                Problem(
                    figure=i,
                    check="calculation",
                    problem=str(exc),
                    fix="Pass the arguments the tool was called with.",
                )
                for i in group
            ]
            continue
        known = {p.url for p in result.provenance}
        result.provenance += [p for p in found.provenance if p.url not in known]
        for index in group:
            verdicts[index] = compare_calculated(index, figures[index], found, question)
    return verdicts


@tool(annotations={"readOnlyHint": True})
async def check_answer(question: str, figures: list[CitedFigure]) -> AnswerCheck:
    """Check the figures in a draft answer against the agency before replying.

    Call it once, with the user's question and every figure the answer will report.
    It reads each series again and reports what is wrong, with a fix: a value that
    differs, a missed scale (thousands), the wrong unit, sign or seasonal adjustment,
    a series for another place, a wrong margin of error, a newer period, and a figure
    that is not published. It covers every agency on this server, and runs the calc_
    tools again for a figure with `calculation`. Correct the problems, add what the notes ask for, check in matched that each series is the one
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
        if figure.calculation:
            continue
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

    verdicts = await _check_calculations(figures, question, result)
    # Only now, because a figure may be there to compare with another agency's.
    for index, series in read.items():
        figure = figures[index]
        verdicts[index] = compare(
            index,
            figure,
            series,
            question,
            {figures[i].period for i, other in read.items() if other is series},
            [other for other in read.values() if other is not series],
        )
    for index, verdict in verdicts.items():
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
