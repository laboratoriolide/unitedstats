"""Does a calculation again for check_answer, and compares the cited result with it."""

from collections.abc import Awaitable, Callable
from typing import NamedTuple

from pydantic import ConfigDict, ValidationError, validate_call

from unitedstats.answer_check.compare import (
    Mismatch,
    Verdict,
    agrees,
    read_cited,
    read_number,
    show,
)
from unitedstats.answer_check.places import question_misfit, said_fits
from unitedstats.answer_check.schemas import (
    Calculation,
    Check,
    CitedFigure,
    Measure,
    Note,
    Problem,
    ReadSeries,
)
from unitedstats.answer_check.units import (
    PERCENT,
    POINTS,
    kind_of,
    multiplier,
    written,
)
from unitedstats.calc.adjust import calc_per_person, calc_real_values
from unitedstats.calc.schemas import AdjustedFigure, AdjustedResult, CombinedEstimate
from unitedstats.calc.survey import calc_acs_total
from unitedstats.core.errors import InvalidInput

Result = AdjustedResult | CombinedEstimate
TOOLS: dict[str, Callable[..., Awaitable[Result]]] = {
    "calc_real_values": calc_real_values,
    "calc_per_person": calc_per_person,
    "calc_acs_total": calc_acs_total,
}


class Answer(NamedTuple):
    """One number the calculation gives, in whole units."""

    name: str
    value: float | None
    units: str | None
    margin: float | None = None
    is_percent: bool = False


async def recalculate(calculation: Calculation) -> Result:
    run = validate_call(config=ConfigDict(extra="forbid"))(TOOLS[calculation.tool])
    try:
        return await run(**calculation.arguments)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()
        )
        raise InvalidInput(
            f"Wrong arguments for {calculation.tool}: {problems}"
        ) from exc


def _amounts(result: AdjustedResult, figure: AdjustedFigure) -> list[Answer]:
    """The results for a period first, and then what they may be confused with."""
    times = multiplier(result.units)
    published = Answer(
        "published figure, before the calculation",
        figure.published * times,
        result.units,
    )
    if result.per_person_units:
        return [
            Answer("amount per person", figure.per_person, result.per_person_units),
            published,
        ]
    margin = figure.real_margin_of_error
    assert figure.real is not None
    return [
        Answer(
            "real value",
            figure.real * times,
            result.units,
            None if margin is None else margin * times,
        ),
        published,
    ]


def _changes(result: AdjustedResult) -> list[Answer]:
    change = result.change
    if change is None:
        return []
    span = f"from {change.first} to {change.last}"
    real = Answer(f"real change {span}", change.real_percent, PERCENT, is_percent=True)
    each = Answer(
        f"change per person {span}", change.per_person_percent, PERCENT, is_percent=True
    )
    published = Answer(
        f"change {span} before the calculation",
        change.published_percent,
        PERCENT,
        is_percent=True,
    )
    main = [each] if result.per_person_units else [real]
    return [*main, published]


def _answers(
    figure: CitedFigure, result: Result, measure: Measure
) -> list[Answer] | str:
    """The number the figure should be and those it may be confused with, or why none."""
    percent = written(figure) in (PERCENT, POINTS)
    if isinstance(result, CombinedEstimate):
        if result.period != figure.period:
            return f"The calculation is for {result.period}, not {figure.period}."
        if measure != "level":
            return "calc_acs_total gives no change between years."
        total = Answer("sum", result.total.estimate, None, result.total.margin_of_error)
        if result.ratio is None:
            return [total]
        times = 100 if percent else 1
        margin = result.ratio.margin_of_error
        ratio = Answer(
            "ratio",
            result.ratio.estimate * times,
            PERCENT if percent else None,
            None if margin is None else margin * times,
            is_percent=percent,
        )
        # A share is below one, so a larger number can only be the sum.
        return [ratio, total] if percent or _is_small(figure) else [total, ratio]
    found = next((f for f in result.figures if f.period == figure.period), None)
    if found is None:
        periods = ", ".join(f.period for f in result.figures)
        return f"The calculation has no {figure.period}. It is for {periods}."
    is_change = measure != "level" or (
        figure.measure is None and percent and kind_of(result.units or "") != PERCENT
    )
    if not is_change:
        return _amounts(result, found)
    changes = _changes(result)
    if not changes:
        return (
            "The figure is a change, and the calculation has one period. Pass the first "
            "period in its arguments too."
        )
    if not measure.startswith("percent") and not percent:
        return (
            "The calculation gives changes in percent. Cite the change in percent, or "
            "the two amounts."
        )
    last = result.figures[-1].period
    if figure.period != last:
        return f"The change is up to {last}, not to {figure.period}."
    return changes


def _is_small(figure: CitedFigure) -> bool:
    return figure.value is not None and abs(read_cited(figure).value) <= 1


def _mismatch(figure: CitedFigure, answers: list[Answer]) -> Mismatch:
    right, *others = answers
    cited = read_cited(figure)
    assert right.value is not None

    def text(answer: Answer) -> str:
        assert answer.value is not None
        kind: Measure = "percent_change" if answer.is_percent else "level"
        # Two decimals are enough to correct an amount.
        value = answer.value if answer.is_percent else round(answer.value, 2)
        if abs(answer.value) < 1:
            value = answer.value
        return show(value, kind, cited.precision)

    use = f"Use {text(right)}."
    start = f"The {right.name} is {text(right)}"
    if cited.value and agrees(cited._replace(value=-cited.value), right.value):
        return Mismatch("value", f"{start}: the sign is the opposite.", use)
    for other in others:
        if other.value is not None and agrees(cited, other.value):
            return Mismatch(
                "value", f"{start}. The answer gives the {other.name}.", use
            )
    if cited.value and not right.is_percent:
        for factor in (1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9):
            if agrees(cited, right.value, factor):
                return Mismatch(
                    "scale",
                    f"{start}, in whole units. The answer's scale is wrong.",
                    f"Write {text(right)}, or name the scale in the unit.",
                )
    return Mismatch("value", f"{start}, not {figure.value}.", use)


def _title(calculation: Calculation, result: Result) -> str:
    if isinstance(result, CombinedEstimate):
        lines = ", ".join(dict.fromkeys(i.variable for i in result.inputs))
        names = list(dict.fromkeys(i.geography for i in result.inputs))
        places = "; ".join(names[:5]) + (
            f" and {len(names) - 5} more" if len(names) > 5 else ""
        )
        divided = ", ".join(dict.fromkeys(i.variable for i in result.of_inputs))
        over = f", divided by {divided}" if divided else ""
        return f"{calculation.tool}: {lines}{over}, {places}, {result.period}"
    known = [
        f"{calculation.tool}: {result.title or result.series_id} from {result.source}",
        result.per_person_units or result.units,
        result.place,
    ]
    if result.price_index and not result.per_person_units:
        known.append(f"in {result.price_index.dollars_of} dollars")
    return "; ".join(k for k in known if k)


def _misplaced(
    result: AdjustedResult, figure: CitedFigure, question: str
) -> str | None:
    series = ReadSeries({}, place=result.place)
    if figure.geography:
        wrong = said_fits(figure.geography, series) == "other"
        return figure.geography if wrong else None
    return question_misfit(series, question, [])


def compare_calculated(
    index: int, figure: CitedFigure, result: Result, question: str
) -> Verdict:
    problems: list[Problem] = []
    notes: list[Note] = []

    def problem(check: Check, text: str, fix: str) -> None:
        problems.append(Problem(figure=index, check=check, problem=text, fix=fix))

    def note(text: str) -> None:
        notes.append(Note(figure=index, note=text))

    assert figure.calculation is not None
    if figure.value is None:
        return Verdict([], [], "The answer gives no value to compare.")
    answers = _answers(figure, result, figure.measure or "level")
    if isinstance(answers, str):
        problem(
            "calculation",
            answers,
            "Correct the figure or the arguments, and check again.",
        )
        return Verdict(problems, notes)
    right = answers[0]
    if right.value is None:
        problem(
            "calculation",
            f"There is no {right.name}, because a percent change from or to a negative "
            "number has no meaning.",
            "Give the two amounts instead.",
        )
        return Verdict(problems, notes)

    cited = read_cited(figure)
    if not agrees(cited, right.value):
        problem(*_mismatch(figure, answers))
    said, need = written(figure), kind_of(right.units or "")
    if said and need and said != need and not (right.is_percent and said == POINTS):
        problem(
            "unit",
            f"The {right.name} is in {right.units}, not in {said}.",
            f"Give the unit as {right.units}.",
        )
    if right.is_percent and said == POINTS and isinstance(result, AdjustedResult):
        problem(
            "unit",
            f"The {right.name} is in percent, not in percentage points.",
            "Write percent.",
        )
    if right.margin is not None:
        shown = show(round(right.margin, 4), "level")
        if figure.margin_of_error is None:
            note(f"Give its margin of error, ±{shown}, at the 90 percent level.")
        elif not agrees(
            read_number(figure.margin_of_error)._replace(word=cited.word), right.margin
        ):
            problem(
                "margin_of_error",
                f"The margin of error is ±{shown}, not ±{figure.margin_of_error}.",
                f"Use ±{shown}.",
            )
    elif figure.margin_of_error is not None:
        note("The calculation gives no margin of error for this figure.")

    if isinstance(result, AdjustedResult):
        if wrong := _misplaced(result, figure, question):
            problem(
                "geography",
                f"The calculation is for {result.place}, not {wrong}.",
                f"Do it for {wrong}, or label the figure and pass "
                f"geography={result.place!r}.",
            )
        if used := result.price_index:
            note(
                f"Say that it is adjusted for inflation, in {used.dollars_of} dollars, "
                f"with the {used.name}."
            )
    note("Say that this is a calculation, not a figure the agency publishes.")
    for warning in result.warnings:
        note(warning)
    title = _title(figure.calculation, result)
    return Verdict(problems, notes, None, title)
