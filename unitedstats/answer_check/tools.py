from datetime import UTC, datetime

from fastmcp.tools import tool

from unitedstats.answer_check.compare import compare, period_end
from unitedstats.answer_check.schemas import (
    AnswerCheck,
    CitedFigure,
    Note,
    Problem,
    Reader,
)
from unitedstats.bls.checks import read_series as read_bls
from unitedstats.core.errors import InvalidInput, UpstreamError, UpstreamUnavailable

MAX_FIGURES = 20

# CitedFigure.source -> function that reads that agency's series again.
READERS: dict[str, Reader] = {"bls": read_bls}


@tool(annotations={"readOnlyHint": True})
async def check_answer(question: str, figures: list[CitedFigure]) -> AnswerCheck:
    """Check the figures in a draft answer against the agency before replying.

    Call it once, with the user's question and every figure the answer will report.
    It reads each series again and reports what is wrong, with a fix: a value that
    differs, a missed scale (thousands), the wrong unit, sign or seasonal adjustment,
    a national series given for a state, a newer period, and a figure that is not
    published. Correct the problems, add what the notes ask for, and do not call a
    figure in not_checked verified.
    Keywords: verify, fact-check, validate numbers, wrong or outdated figure.
    """
    if not 1 <= len(figures) <= MAX_FIGURES:
        raise InvalidInput(f"Give 1 to {MAX_FIGURES} figures.")
    result = AnswerCheck(
        problems=[], confirmed=[], not_checked=[], notes=[], provenance=[]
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

    this_year = datetime.now(UTC).year
    for source, group in by_source.items():
        # The year before is the base of changes. This year and the last show
        # whether a newer period is out.
        years = {this_year - 1, this_year}
        for _, figure, _ in group:
            year = int(figure.period[:4])
            years |= {min(year, this_year), min(year, this_year) - 1}
        ids = list(dict.fromkeys(series_id for _, _, series_id in group))
        try:
            reading = await READERS[source](ids, years)
        except (UpstreamError, UpstreamUnavailable) as exc:
            result.not_checked += [
                Note(figure=index, note=str(exc)) for index, _, _ in group
            ]
            continue
        result.provenance += reading.provenance
        newest = {
            series_id: max(period_end(f.period) for _, f, s in group if s == series_id)
            for series_id in ids
        }
        for index, figure, series_id in group:
            series = reading.series.get(series_id)
            if series is None:
                result.problems.append(
                    Problem(
                        figure=index,
                        check="series",
                        problem=f"{source.upper()} returned no data for {series_id!r} "
                        "in the years needed.",
                        fix="Check the series ID and the period.",
                    )
                )
                continue
            problems, notes, unchecked = compare(
                index,
                figure,
                series,
                question,
                period_end(figure.period) == newest[series_id],
            )
            if unchecked:
                result.not_checked.append(Note(figure=index, note=unchecked))
                continue
            result.problems += problems
            result.notes += notes
            if not problems:
                result.confirmed.append(index)
    result.problems.sort(key=lambda p: p.figure)
    result.not_checked.sort(key=lambda n: n.figure)
    result.notes.sort(key=lambda n: n.figure)
    result.confirmed.sort()
    return result
