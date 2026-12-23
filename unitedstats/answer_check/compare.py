"""Compare one cited figure with the series it cites. No network calls here.

A cited value agrees when the published one, rounded to the cited precision, gives
it: '159.5' million agrees with 159,543 thousand. Adapted from MapleStats.
"""

import calendar
import re
from decimal import Decimal
from typing import NamedTuple, get_args

from unitedstats.answer_check.schemas import (
    Check,
    CitedFigure,
    Measure,
    Note,
    Problem,
    ReadSeries,
    clean_number,
)
from unitedstats.planner.topics import states_named

SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
# "2 million" must not agree with 2.4 million, although it rounds to it.
MAX_RELATIVE_TOLERANCE = 0.05
KINDS = {
    "a percent": re.compile(r"percent|%", re.IGNORECASE),
    "an index": re.compile(r"\bindex", re.IGNORECASE),
    "dollars": re.compile(r"dollar|\$", re.IGNORECASE),
}
CHANGE_TEXT: dict[Measure, str] = {
    "change": "change from the period before",
    "percent_change": "percent change from the period before",
    "change_12_months": "change over 12 months",
    "percent_change_12_months": "percent change over 12 months",
}


class Verdict(NamedTuple):
    problems: list[Problem]
    notes: list[Note]
    not_checked: str | None = None  # why, when the figure could not be compared


class Cited(NamedTuple):
    value: float
    precision: float
    word: float | None  # the scale word in the unit, as a number


class Mismatch(NamedTuple):
    check: Check
    problem: str
    fix: str


# Periods


def _parts(period: str) -> tuple[int, str, int]:
    """'2026-11' -> (2026, 'M', 11); a year is (2026, 'A', 1)."""
    year, _, rest = period.partition("-")
    if not rest:
        return int(year), "A", 1
    if rest[0] in "QH":
        return int(year), rest[0], int(rest[1:])
    return int(year), "M", int(rest)


PER_YEAR = {"A": 1, "H": 2, "Q": 4, "M": 12}


def _write(year: int, kind: str, number: int) -> str:
    if kind == "A":
        return str(year)
    return f"{year}-{number:02d}" if kind == "M" else f"{year}-{kind}{number}"


def base_period(period: str, measure: Measure) -> str:
    """The earlier period a change is measured from."""
    year, kind, number = _parts(period)
    if measure.endswith("12_months"):
        return _write(year - 1, kind, number)
    if number > 1:
        return _write(year, kind, number - 1)
    return _write(year - 1, kind, PER_YEAR[kind])


def period_end(period: str) -> tuple[int, int]:
    """(year, last month), to order periods of different lengths."""
    year, kind, number = _parts(period)
    return year, number * 12 // PER_YEAR[kind]


# Published values


def value_at(series: ReadSeries, period: str) -> tuple[float | None, bool]:
    """(value, whether it is our own average). A year is averaged if complete."""
    seen = series.observations.get(period)
    if seen is not None:
        return seen.value, False
    year, kind, _ = _parts(period)
    if kind != "A":
        return None, False
    for part in "MQH":
        values = [
            series.observations[p].value
            for n in range(1, PER_YEAR[part] + 1)
            if (p := _write(year, part, n)) in series.observations
        ]
        numbers = [v for v in values if v is not None]
        if len(numbers) == PER_YEAR[part]:
            return sum(numbers) / len(numbers), True
    return None, False


def measured(series: ReadSeries, period: str, measure: Measure) -> float | None:
    now = value_at(series, period)[0]
    if measure == "level" or now is None:
        return now
    before = value_at(series, base_period(period, measure))[0]
    if before is None:
        return None
    if not measure.startswith("percent"):
        return now - before
    return (now / before - 1) * 100 if before else None


def latest_like(series: ReadSeries, period: str) -> str | None:
    """The newest period with a value, of the same length as the one cited."""
    kind = _parts(period)[1]
    periods = {p for p in series.observations if _parts(p)[1] == kind}
    if kind == "A":
        periods |= {p[:4] for p in series.observations}
    with_value = [p for p in periods if value_at(series, p)[0] is not None]
    return max(with_value, key=period_end, default=None)


# Numbers


def read_cited(figure: CitedFigure) -> Cited:
    number = Decimal(clean_number(str(figure.value)))
    exponent = number.as_tuple().exponent
    assert isinstance(exponent, int)
    word = 1.0
    for name, scale in SCALES.items():
        # "per thousand" is a rate, not a scale.
        if re.search(rf"(?<!\bper )\b{name}s?\b", figure.unit or "", re.IGNORECASE):
            word *= scale
    return Cited(float(number), 10.0 ** min(0, exponent), None if word == 1 else word)


def _agrees(cited: Cited, published: float, factor: float = 1) -> bool:
    tolerance = cited.precision / 2
    if cited.word:
        tolerance = min(tolerance, MAX_RELATIVE_TOLERANCE * abs(cited.value))
    scale = (cited.word or 1) * factor
    slack = 1e-9 * max(1.0, abs(published))
    return abs(cited.value * scale - published) <= tolerance * scale + slack


def _multiplier(units: str | None) -> float:
    return 1e3 if (units or "").lower().startswith("thousands") else 1.0


def _show(value: float, measure: Measure, precision: float = 1) -> str:
    if measure.startswith("percent"):
        places = max(1, -Decimal(str(precision)).adjusted())
        return f"{value:,.{places}f}%"
    return f"{round(value, 6):,.12g}"


def _kind(unit: str | None) -> str | None:
    return next((k for k, pattern in KINDS.items() if pattern.search(unit or "")), None)


def _full(series: ReadSeries, period: str, measure: Measure) -> float | None:
    """The published figure in whole units: 159,543 thousand is 159,543,000."""
    value = measured(series, period, measure)
    if value is None or measure.startswith("percent"):
        return value
    return value * _multiplier(series.units)


def _mismatch(
    cited: Cited, figure: CitedFigure, series: ReadSeries, measure: Measure
) -> Mismatch:
    """Say how a figure that does not agree is wrong."""
    full = _full(series, figure.period, measure)
    assert full is not None
    what = "figure" if measure == "level" else CHANGE_TEXT[measure]
    shown = _show(full, measure, cited.precision)
    published = f"The published {what} for {figure.period} is {shown}"
    if measure != "level":
        published = f"The {what} to {figure.period} is {shown}"
    use = f"Use {shown}, or check the series, the period and the measure."
    if cited.value and _agrees(cited._replace(value=-cited.value), full):
        return Mismatch(
            "value",
            f"{published}: the sign is the opposite.",
            f"Say it {'rose' if full > 0 else 'fell'}, and pass a fall as negative.",
        )
    if not measure.startswith("percent") and cited.value:
        for factor in (1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9):
            if _agrees(cited, full, factor):
                return Mismatch(
                    "scale",
                    f"{published}, in whole units. The answer's scale is wrong.",
                    f"Write {shown}, or name the scale (thousand, million) in the unit.",
                )
    extra = ""
    if figure.measure is None and _kind(figure.unit) == "a percent":
        in_percent: tuple[Measure, ...] = ("percent_change", "percent_change_12_months")
        changes = [
            f"{_show(c, m, cited.precision)} ({CHANGE_TEXT[m]})"
            for m in in_percent
            if (c := measured(series, figure.period, m)) is not None
        ]
        if changes and _kind(series.units) != "a percent":
            extra = f" In percent, the series moved {' and '.join(changes)}."
    return Mismatch(
        "value",
        f"{published}, not {figure.value}.{extra} The cited one may come from an "
        "earlier release.",
        use,
    )


def _asks_for(question: str, period: str) -> bool:
    """Whether the question names the cited year or month itself."""
    year, kind, number = _parts(period)
    if str(year) in question:
        return True
    if kind != "M":
        return False
    name = calendar.month_name[number]
    # "may" is also a verb.
    flags = re.NOFLAG if name == "May" else re.IGNORECASE
    return re.search(rf"\b{name}\b", question, flags) is not None


def compare(
    index: int,
    figure: CitedFigure,
    series: ReadSeries,
    question: str,
    newest_cited: bool,
) -> Verdict:
    """`newest_cited`: no other figure cites a later period of the same series."""
    problems: list[Problem] = []
    notes: list[Note] = []

    def problem(check: Check, text: str, fix: str) -> None:
        problems.append(Problem(figure=index, check=check, problem=text, fix=fix))

    def note(text: str) -> None:
        notes.append(Note(figure=index, note=text))

    period = figure.period
    latest = latest_like(series, period)
    measure: Measure = figure.measure or "level"
    full = _full(series, period, measure)

    missing = period
    if value_at(series, period)[0] is not None:
        missing = base_period(period, measure)
    if full is None and _parts(missing)[1] == "A":
        months = [p for p in series.observations if p.startswith(f"{missing}-")]
        if months:
            return Verdict(
                [],
                [],
                f"The source does not give {missing} as a year, and some of its months "
                "or quarters have no value, so it cannot be averaged.",
            )

    if figure.value is None:
        if full is not None:
            problem(
                "not_published",
                f"The answer says there is no figure, but {period} is published: "
                f"{_show(full, measure)}.",
                "Report it.",
            )
        return Verdict(problems, notes)

    if full is None:
        seen = series.observations.get(missing)
        why = f" ({' '.join(seen.footnotes)})" if seen and seen.footnotes else ""
        text = f"The source has no value for {missing}{why}"
        if missing != period:
            text += f", so the {CHANGE_TEXT[measure]} to {period} cannot be computed"
        problem(
            "not_published",
            f"{text}." + (f" The latest is {latest}." if latest else ""),
            "Say it is not published. Do not estimate it.",
        )
        return Verdict(problems, notes)

    cited = read_cited(figure)
    agrees = _agrees(cited, full)
    if not agrees and figure.measure is None:
        for other in get_args(Measure)[1:]:
            change = _full(series, period, other)
            if change is not None and _agrees(cited, change):
                agrees, measure, full = True, other, change
                note(
                    f"This matches the {CHANGE_TEXT[other]}, not the level. "
                    "The answer must say so."
                )
                break

    if agrees:
        said, actual = _kind(figure.unit), _kind(series.units)
        if measure == "level" and said and actual and said != actual:
            problem(
                "unit",
                f"The series is {actual} ({series.units}), not {said}.",
                f"Give the unit as {series.units}.",
            )
        if isinstance(figure.value, int) and not cited.word and full % 1:
            note(f"Rounded: the figure is {_show(full, measure, 0.1)}.")
    elif series.units is None and any(_agrees(cited, full * f) for f in (1e3, 1e6)):
        agrees = True
        note(
            f"The source gives {_show(full, measure)}. This server does not know the "
            "unit of this series: confirm the scale."
        )
    elif (
        value_at(series, period)[1]
        and abs(cited.value - full) <= 1.5 * cited.precision
        and not cited.word
    ):
        agrees = True
        note(
            f"Our average of {period} is {_show(full, measure)}. The agency's own annual "
            "figure can differ in the last digit."
        )
    else:
        problem(*_mismatch(cited, figure, series, measure))

    if series.seasonally_adjusted is not None:
        actual_sa = "" if series.seasonally_adjusted else "not "
        if figure.seasonally_adjusted is None:
            note(f"Say that the figure is {actual_sa}seasonally adjusted.")
        elif figure.seasonally_adjusted != series.seasonally_adjusted:
            problem(
                "seasonal_adjustment",
                f"The series is {actual_sa}seasonally adjusted; the answer says the "
                "opposite.",
                f"Say {actual_sa}seasonally adjusted, or cite the other series.",
            )
    if (
        series.adjusted_twin
        and measure in ("change", "percent_change")
        and _parts(period)[1] != "A"
        and not re.search(
            r"unadjusted|not (seasonally )?adjusted", question, re.IGNORECASE
        )
    ):
        problem(
            "seasonal_adjustment",
            "A change from the period before mixes in the usual seasonal swing, because "
            "this series is not seasonally adjusted.",
            f"Use {series.adjusted_twin}, the adjusted series.",
        )

    places = states_named(figure.geography or question)
    if series.national and places:
        problem(
            "geography",
            f"The series is for the whole United States, not {', '.join(places)}.",
            "Use a state series, or label the figure as national and pass "
            "geography='United States'.",
        )

    if (
        newest_cited
        and latest
        and period_end(latest) > period_end(period)
        and not _asks_for(question, period)
    ):
        newest = _full(series, latest, measure)
        shown = f" ({_show(newest, measure)})" if newest is not None else ""
        problem(
            "newer_period",
            f"A newer period is published: {latest}{shown}.",
            f"Report {latest}, or say why the answer uses {period}.",
        )

    seen = series.observations.get(period)
    if seen and seen.preliminary:
        note(f"{period} is preliminary. The answer must say so.")
    return Verdict(problems, notes)
