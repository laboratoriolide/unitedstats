"""Compare one cited figure with the series it cites. No network calls here.

A cited value agrees when the published one, rounded to the cited precision, gives
it: '159.5' million agrees with 159,543 thousand. Adapted from MapleStats.
"""

import math
import re
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import NamedTuple, get_args

from unitedstats.answer_check.periods import (
    GAP,
    PER_YEAR,
    asked,
    parts,
    period_end,
    write,
    year_before,
)
from unitedstats.answer_check.places import UNNAMED, question_misfit, said_fits
from unitedstats.answer_check.schemas import (
    Check,
    CitedFigure,
    Measure,
    Note,
    Problem,
    ReadSeries,
    clean_number,
)
from unitedstats.answer_check.units import (
    INDEX,
    NAMES,
    PERCENT,
    fits,
    multiplier,
    needed,
    scale_word,
    written,
)
from unitedstats.calc.tools import calc_difference_test

# "2 million" must not agree with 2.4 million, although it rounds to it.
MAX_RELATIVE_TOLERANCE = 0.05
# These ask for the newest figure even next to a date. "Current dollars" and "current
# account" do not.
LATEST = re.compile(
    r"\b(latest|most recent|newest|currently|current"
    r"(?! (dollars?|prices?|accounts?|population survey)\b))\b",
    re.IGNORECASE,
)
# Questions whose right answer can be an older period than the one they name.
HISTORY = re.compile(
    r"\b((?<!how )(high|low)|highest|lowest|peak(ed)?|record|since|before|after|prior|worst|best"
    r"|largest|biggest|smallest|maximum|minimum)\b",
    re.IGNORECASE,
)
# "Released in December" asks for a figure of an earlier month.
RELEASE = re.compile(
    r"\b(released|published|announced|issued|reported|came out) (in|on)\b",
    re.IGNORECASE,
)
# These ask for the figure as it was before revisions.
FIRST_RELEASE = re.compile(
    r"\b(first|initially|originally) (\w+ )?"
    r"(report|publish|releas|estimat|announc|print)(ed|e|s|es)?\b"
    r"|\b(first|initial|original|advance) "
    r"(estimate|figure|number|print|reading|release)s?\b"
    r"|\bbefore (it was |they were |being |the |any )?(\w+ )?revis(ed|ions?)\b"
    r"|\bvintage\b",
    re.IGNORECASE,
)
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
    matched: str = ""  # which series it was compared with


class Cited(NamedTuple):
    value: float
    precision: float
    word: float | None  # the scale word in the unit, as a number


class Match(NamedTuple):
    measure: Measure
    full: float
    note: str | None = None


class Mismatch(NamedTuple):
    check: Check
    problem: str
    fix: str


def base_period(series: ReadSeries, period: str, measure: Measure) -> str:
    """The earlier period a change is measured from."""
    year, kind, number = parts(period)
    yearly = measure.endswith("12_months")
    if kind == "D":
        # The last day with a figure: there is none for weekends and holidays.
        target = year_before(period) if yearly else date.fromisoformat(period)
        days = [
            p
            for p in series.observations
            if parts(p).kind == "D"
            and (p <= target.isoformat() if yearly else p < period)
            and date.fromisoformat(p) >= target - GAP
        ]
        return max(days, default=target.isoformat())
    if yearly or kind == "R":
        return write(year - 1, kind, number)
    if number > 1:
        return write(year, kind, number - 1)
    return write(year - 1, kind, PER_YEAR[kind])


# Published values


def value_at(series: ReadSeries, period: str) -> tuple[float | None, bool]:
    """(value, whether it is our own average or sum). A year needs all its parts."""
    seen = series.observations.get(period)
    if seen is not None:
        return seen.value, False
    year, kind, _ = parts(period)
    if kind != "A" or series.yearly not in ("average", "sum"):
        return None, False
    for part in "MQH":
        values = [
            series.observations[p].value
            for n in range(1, PER_YEAR[part] + 1)
            if (p := write(year, part, n)) in series.observations
        ]
        numbers = [v for v in values if v is not None]
        if len(numbers) == PER_YEAR[part]:
            whole = sum(numbers)
            return whole / (len(numbers) if series.yearly == "average" else 1), True
    return None, False


def _partial(series: ReadSeries, period: str) -> str | None:
    seen = series.observations.get(period)
    return seen.partial if seen else None


def measured(series: ReadSeries, period: str, measure: Measure) -> float | None:
    now = value_at(series, period)[0]
    if measure == "level" or now is None:
        return now
    if _overlaps(period):
        return None
    base = base_period(series, period, measure)
    if _partial(series, period) or _partial(series, base):
        return None
    before = value_at(series, base)[0]
    if before is None:
        return None
    if not measure.startswith("percent"):
        return now - before
    return (now / before - 1) * 100 if before else None


def _overlaps(period: str) -> bool:
    """Whether it shares years with the period before, as 5-year estimates do."""
    _, kind, number = parts(period)
    return kind == "R" and number > 1


def latest_like(series: ReadSeries, period: str) -> str | None:
    """The newest period with a value, of the same length as the one cited."""
    kind = parts(period).kind
    periods = {p for p in series.observations if parts(p).kind == kind}
    if kind == "A" and series.yearly:
        periods |= {p[:4] for p in series.observations}
    with_value = [
        p
        for p in periods
        if value_at(series, p)[0] is not None
        and not _partial(series, p)
        and not ((seen := series.observations.get(p)) and seen.forecast)
    ]
    return max(with_value, key=period_end, default=None)


# Numbers


def read_number(text: str | float) -> Cited:
    number = Decimal(clean_number(str(text)))
    exponent = number.as_tuple().exponent
    assert isinstance(exponent, int)
    return Cited(float(number), 10.0 ** min(0, exponent), None)


def read_cited(figure: CitedFigure) -> Cited:
    assert figure.value is not None
    return read_number(figure.value)._replace(word=scale_word(figure.unit))


def agrees(cited: Cited, published: float, factor: float = 1) -> bool:
    tolerance = cited.precision / 2
    if cited.word:
        tolerance = min(tolerance, MAX_RELATIVE_TOLERANCE * abs(cited.value))
    scale = (cited.word or 1) * factor
    slack = 1e-9 * max(1.0, abs(published))
    return abs(cited.value * scale - published) <= tolerance * scale + slack


def show(value: float, measure: Measure, precision: float = 1) -> str:
    if measure.startswith("percent"):
        places = max(1, -Decimal(str(precision)).adjusted())
        return f"{value:,.{places}f}%"
    # A sum of money has cents; more decimals would show rounding noise.
    text = f"{value:,.{2 if abs(value) >= 1e6 else 6}f}"
    return text.rstrip("0").rstrip(".")


def _full(series: ReadSeries, period: str, measure: Measure) -> float | None:
    """The published figure in whole units: 159,543 thousand is 159,543,000."""
    value = measured(series, period, measure)
    if value is None or measure.startswith("percent"):
        return value
    return value * multiplier(series.units)


def _december(series: ReadSeries, period: str, measure: Measure) -> float | None:
    """A yearly change from the last month or quarter of one year to the next's."""
    year, kind, _ = parts(period)
    if kind != "A" or measure == "level" or series.yearly != "average":
        return None
    yearly: Measure = (
        "percent_change_12_months"
        if measure.startswith("percent")
        else "change_12_months"
    )
    for part in "MQH":
        last = write(year, part, PER_YEAR[part])
        if (change := _full(series, last, yearly)) is not None:
            return change
    return None


def _last_digit(series: ReadSeries, measure: Measure) -> float:
    """One unit in the last digit the agency would print, in whole units."""
    if measure.startswith("percent"):
        return 0.1
    places = (
        Decimal(str(o.value)).as_tuple().exponent
        for o in series.observations.values()
        if o.value is not None
    )
    printed = min((p for p in places if isinstance(p, int)), default=0)
    # Numbers are read as decimals, so 159543 is held as 159543.0.
    whole = all(
        o.value is None or o.value % 1 == 0 for o in series.observations.values()
    )
    return (1 if whole else 10.0**printed) * multiplier(series.units)


def _candidates(figure: CitedFigure, measure: Measure) -> list[Measure]:
    """The measures the figure may be, the likeliest first."""
    if figure.measure is None:
        return list(get_args(Measure))
    if written(figure) == PERCENT and measure in ("change", "change_12_months"):
        # "Rose 3.7 percent" is often passed as a change.
        return [measure, _other_unit(measure)]
    return [measure]


def _other_unit(measure: Measure) -> Measure:
    """The same change in percent, or in units."""
    if measure.startswith("percent_"):
        return "change" if measure == "percent_change" else "change_12_months"
    return "percent_change" if measure == "change" else "percent_change_12_months"


def _find_match(
    cited: Cited, figure: CitedFigure, series: ReadSeries, asked_for: Measure
) -> Match | None:
    """What the figure agrees with. One in the right unit is preferred."""
    period = figure.period
    candidates = _candidates(figure, asked_for)
    found = [
        Match(m, full)
        for m in candidates
        if (full := _full(series, period, m)) is not None and agrees(cited, full)
    ]
    found.sort(key=lambda match: not fits(figure, series.units, match.measure))
    own = value_at(series, period)[1]
    if found:
        match = found[0]
        if match.measure != asked_for:
            instead = "level" if asked_for == "level" else CHANGE_TEXT[asked_for]
            note = (
                f"This matches the {CHANGE_TEXT[match.measure]}, not the {instead}. "
                "The answer must say so."
            )
            return match._replace(note=note)
        if own:
            return match._replace(
                note=f"{_ours(series, period).capitalize()} was used; the source's own "
                "figure for the year was not read."
            )
        return match

    for m in candidates:
        december = _december(series, period, m)
        if december is not None and agrees(cited, december):
            return Match(
                m,
                december,
                f"This is the change from the end of {int(period) - 1} to the end of "
                f"{period}, not between yearly averages. The answer must say so.",
            )
    full = _full(series, period, asked_for)
    seen = series.observations.get(period)
    if (
        asked_for == "level"
        and seen
        and seen.or_rounded is not None
        and agrees(cited, seen.or_rounded)
    ):
        return Match(
            asked_for,
            seen.or_rounded,
            f"This server computes {seen.value} from rounded data, and the agency's own "
            f"figure can be {seen.or_rounded}.",
        )
    # A sum of published months has no last digit to differ in.
    if full is None or not own or cited.word or series.yearly != "average":
        return None
    allowed = cited.precision / 2 + min(cited.precision, _last_digit(series, asked_for))
    if abs(cited.value - full) > allowed:
        return None
    return Match(
        asked_for,
        full,
        f"{_ours(series, period).capitalize()} gives "
        f"{_show_at(series, period, full, asked_for)}. The "
        "agency's own annual figure can differ in the last digit.",
    )


def _ours(series: ReadSeries, period: str) -> str:
    return f"our {series.yearly} of the months or quarters of {period}"


def _show_at(
    series: ReadSeries,
    period: str,
    value: float,
    measure: Measure,
    precision: float = 1,
) -> str:
    """As `_show`, with one digit more than its months if it is our own average."""
    if value_at(series, period)[1] and not measure.startswith("percent"):
        value = round(value, 1 - round(math.log10(_last_digit(series, measure))))
    return show(value, measure, precision)


def _mismatch(
    cited: Cited, figure: CitedFigure, series: ReadSeries, measure: Measure
) -> Mismatch:
    """Say how a figure that does not agree is wrong."""
    full = _full(series, figure.period, measure)
    assert full is not None
    shown = _show_at(series, figure.period, full, measure, cited.precision)
    use = f"Use {shown}, or check the series, the period and the measure."
    published = f"The published figure for {figure.period} is {shown}"
    if measure != "level":
        published = f"The {CHANGE_TEXT[measure]} to {figure.period} is {shown}"
    if value_at(series, figure.period)[1]:
        use = (
            f"Read the agency's own figure for {figure.period}, or give {shown} and say "
            f"that it comes from the {series.yearly} of its months or quarters."
        )
        published = f"By {_ours(series, figure.period)}, the figure is {shown}"
        if measure != "level":
            published = f"By {_ours(series, figure.period)}, the change is {shown}"
            december = _december(series, figure.period, measure)
            if december is not None:
                published += (
                    f" (from the end of the year before to its own end, "
                    f"{show(december, measure, cited.precision)})"
                )
    if cited.value and agrees(cited._replace(value=-cited.value), full):
        if measure == "level":
            return Mismatch(
                "value",
                f"{published}: the sign is the opposite.",
                "Check whether it is a surplus or a deficit, and pass the figure with "
                "the sign the source gives it.",
            )
        return Mismatch(
            "value",
            f"{published}: the sign is the opposite.",
            f"Say it {'rose' if full > 0 else 'fell'}, and pass a fall as negative.",
        )
    if not measure.startswith("percent") and cited.value:
        for factor in (1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9):
            if agrees(cited, full, factor):
                return Mismatch(
                    "scale",
                    f"{published}, in whole units. The answer's scale is wrong.",
                    f"Write {shown}, or name the scale (thousand, million) in the unit.",
                )
    extra = ""
    if figure.measure is None and written(figure) == PERCENT:
        in_percent: tuple[Measure, ...] = ("percent_change", "percent_change_12_months")
        changes = [
            f"{show(c, m, cited.precision)} ({CHANGE_TEXT[m]})"
            for m in in_percent
            if (c := measured(series, figure.period, m)) is not None
        ]
        if changes and needed(series.units, "level") != PERCENT:
            extra = f" In percent, the series moved {' and '.join(changes)}."
    return Mismatch(
        "value",
        f"{published}, not {figure.value}.{extra} The cited one may come from an "
        "earlier release.",
        use,
    )


def _next(period: str, steps: int) -> str:
    """The month or quarter that many steps later. A day counts as its month."""
    year, kind, number = parts(period)
    if kind == "D":
        kind, number = "M", number // 100
    later = number - 1 + steps
    size = PER_YEAR[kind]
    return write(year + later // size, kind, later % size + 1)


def _check_period(
    period: str, series: ReadSeries, question: str, cited: set[str]
) -> tuple[bool, str | None]:
    """(whether the question asks for this period, the other one it asks for).

    `cited`: the periods of every figure from this series.
    """
    year, kind, _ = parts(period)
    months = asked(question, kind)
    if not months:
        return str(year) in question, None

    def names(other: str) -> bool:
        year, kind, number = parts(other)
        if kind == "D":
            number //= 100
        return bool({(year, number), (None, number)} & asked(question, kind))

    if names(period):
        return True, None
    # Another figure answers the question, or the question can mean another period.
    if any(map(names, cited)) or HISTORY.search(question) or LATEST.search(question):
        return False, None
    if RELEASE.search(question):
        # The month or quarter before is the one that came out then.
        return any(names(_next(period, n)) for n in (1, 2)), None
    latest = latest_like(series, period) or period
    unit = "M" if kind == "D" else kind
    wanted = [
        write(y or parts(latest).year, unit, n)
        for y, n in sorted(months, key=lambda month: (month[0] or 0, month[1]))
    ]
    for other in wanted:
        held = [o for p, o in series.observations.items() if p.startswith(other)]
        # When there is no figure for it yet, the one before is the best answer.
        if period_end(other) <= period_end(latest) and (
            not held or any(o.value is not None for o in held)
        ):
            return False, other
    return False, None


def _check_unit(
    figure: CitedFigure, series: ReadSeries, match: Match, precision: float
) -> tuple[str, str] | None:
    """(what is wrong with the unit, the fix)."""
    measure = match.measure
    if fits(figure, series.units, measure):
        return None
    said, need = written(figure), needed(series.units, measure)
    assert said is not None and need is not None
    if measure == "level":
        named = NAMES.get(need)
        is_in = f"is {named} ({series.units})" if named else f"is in {series.units}"
        return f"The series {is_in}, not {NAMES.get(said, said)}.", (
            f"Give the unit as {series.units}."
        )
    unit = "index points" if need == INDEX else need
    amount = show(match.full, measure, precision).removesuffix("%")
    fix = f"Write {amount} {unit}"
    if {said, need} & {PERCENT} and match.note is None:
        other = _other_unit(measure)
        value = _full(series, figure.period, other)
        if value is not None:
            shown = show(value, other, precision).removesuffix("%")
            fix += f", or {shown} {said} with measure={other!r}"
    return f"The {CHANGE_TEXT[measure]} is in {unit}, not in {said}.", f"{fix}."


def _describe(series_id: str, series: ReadSeries) -> str:
    adjusted = {
        True: "seasonally adjusted",
        False: "not seasonally adjusted",
        None: None,
    }
    known = [
        f"{series.title} ({series_id})" if series.title else series_id,
        series.units,
        series.place,
        adjusted[series.seasonally_adjusted],
    ]
    return "; ".join(k for k in known if k)


def _unchecked(figure: CitedFigure, series: ReadSeries, shown: str) -> str | None:
    """What this server could not compare, for a figure whose value agrees."""
    missing = [] if series.described else ["what the series measures"]
    if series.units is None:
        missing.append("its unit")
    # An ID that names the series says when these do not apply to it.
    if (figure.geography or not series.described) and not (
        series.place or series.partners
    ):
        missing.append("its place")
    elif series.place and series.place.startswith(UNNAMED):
        missing.append(f"its place, {series.place}")
    if series.seasonally_adjusted is None and (
        figure.seasonally_adjusted is not None or not series.described
    ):
        missing.append("its seasonal adjustment")
    if not missing:
        return None
    text = f"Not checked, because this server does not know it: {', '.join(missing)}."
    if not series.described:
        text += " Confirm that this is the series the question asks about."
    if series.units is None:
        text += f" The source gives {shown}: confirm the scale."
    return text


def _check_margin(
    figure: CitedFigure,
    series: ReadSeries,
    measure: Measure,
    cited: Cited,
    problem: Callable[[Check, str, str], None],
    note: Callable[[str], None],
) -> None:
    now = series.observations.get(figure.period)
    margin = now.margin_of_error if now else None
    if margin is None:
        if figure.margin_of_error is not None:
            note("The source gives no margin of error for this figure.")
        return
    full = margin * multiplier(series.units)
    if measure == "level":
        shown = show(full, "level")
        if figure.margin_of_error is None:
            level = series.margin_level
            note(f"Give its margin of error, ±{shown}, at the {level} percent level.")
        elif not agrees(
            read_number(figure.margin_of_error)._replace(word=cited.word), full
        ):
            problem(
                "margin_of_error",
                f"The published margin of error is ±{shown}, not "
                f"±{figure.margin_of_error}.",
                f"Use ±{shown}.",
            )
        return
    if not series.separate_samples:
        return
    before = series.observations.get(base_period(series, figure.period, measure))
    if before is None or before.value is None or before.margin_of_error is None:
        return
    assert now is not None and now.value is not None
    if not (margin or before.margin_of_error):
        return
    test = calc_difference_test(before.value, before.margin_of_error, now.value, margin)
    note(test.conclusion)


def compare(
    index: int,
    figure: CitedFigure,
    series: ReadSeries,
    question: str,
    cited_periods: set[str],
    others: list[ReadSeries],
) -> Verdict:
    """`cited_periods`: of every figure from this series. `others`: the other series."""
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

    kinds = {parts(p).kind for p in series.observations}
    kind = parts(period).kind
    if kind not in kinds and not (kind == "A" and series.yearly):
        examples = sorted(
            {parts(p).kind: p for p in sorted(series.observations)}.values()
        )
        problem(
            "period",
            f"The source has no figures by periods like {period} for this series. Its "
            f"periods look like {', '.join(examples)}.",
            "Cite a period the source publishes.",
        )
        return Verdict(problems, notes)
    if kind not in kinds and series.yearly == "unknown":
        return Verdict(
            [],
            [],
            "This server has no yearly figure for this series, and its months or "
            "quarters do not give the agency's by an average or a sum.",
        )
    if _overlaps(period) and measure != "level":
        return Verdict(
            [], [], "This server does not check changes between 5-year estimates."
        )

    cited = read_cited(figure) if figure.value is not None else None
    match = _find_match(cited, figure, series, measure) if cited else None
    missing = period
    if value_at(series, period)[0] is not None and measure != "level":
        missing = base_period(series, period, measure)
        for part in (period, missing):
            if covers := _partial(series, part):
                problem(
                    "period",
                    f"{part} is not over: it covers {covers}. A change against a full "
                    "period is not valid.",
                    "Compare the same months of both years, or full periods only.",
                )
                return Verdict(problems, notes)
    if match is None and full is None and missing not in series.observations:
        months = [p for p in series.observations if p.startswith(f"{missing}-")]
        if parts(missing).kind == "A" and months:
            return Verdict(
                [],
                [],
                f"The source does not give {missing} as a year, and some of its months "
                "or quarters have no value, so this server cannot compute it.",
            )
        read = [p for p in series.observations if parts(p).kind == kind]
        if not read or period_end(missing) < min(map(period_end, read)):
            return Verdict(
                [],
                [],
                f"This server has no figure for {missing}, and its data may not go back "
                "that far.",
            )

    if cited is None:
        if full is not None:
            own = value_at(series, period)[1]
            problem(
                "not_published",
                "The answer says there is no figure, but "
                + (
                    f"{_ours(series, period)} gives"
                    if own
                    else f"{period} is published:"
                )
                + f" {_show_at(series, period, full, measure)}.",
                "Report it.",
            )
        return Verdict(problems, notes)

    if match is None and full is None:
        seen = series.observations.get(missing)
        why = f" ({' '.join(seen.footnotes)})" if seen and seen.footnotes else ""
        text = f"The source has no value for {missing}{why}"
        if missing != period:
            text += f", so the {CHANGE_TEXT[measure]} to {period} cannot be computed"
        problem(
            "not_published",
            f"{text}."
            + (" There is none for weekends and holidays." if kind == "D" else "")
            + (f" The latest is {latest}." if latest else ""),
            "Say it is not published. Do not estimate it.",
        )
        return Verdict(problems, notes)

    same = match is not None
    unsure = None
    if match:
        measure, full = match.measure, match.full
        if match.note:
            note(match.note)
        if wrong_unit := _check_unit(figure, series, match, cited.precision):
            problem("unit", *wrong_unit)
        if isinstance(figure.value, int) and not cited.word and full % 1:
            note(f"Rounded: the figure is {show(full, measure, 0.1)}.")
    elif (
        series.units is None
        and full is not None
        and any(agrees(cited, full * f) for f in (1e3, 1e6))
    ):
        # The unit may be thousands or millions. `_unchecked` says so.
        same = True
    else:
        wrong_value = _mismatch(cited, figure, series, measure)
        if (
            wrong_value.check != "value"
            or series.release
            or not FIRST_RELEASE.search(question)
        ):
            problem(*wrong_value)
    assert full is not None
    if series.release:
        first = (series.first_releases or {}).get(period)
        if first and first != series.release and FIRST_RELEASE.search(question):
            note(
                f"{period} was first published in {first}. This figure is from the later "
                f"report of {series.release}."
            )
    elif FIRST_RELEASE.search(question):
        unsure = (
            "The question asks for the figure before revisions, and this check reads only "
            f"the current one, which {'agrees' if same else 'differs'}: "
            f"{_show_at(series, period, full, measure, cited.precision)}. Check the "
            "first one with us_get_vintage, or with phillyfed_get_payroll_revisions if "
            "it is the national number of payroll jobs."
        )
    if same:
        unchecked = _unchecked(figure, series, show(full, measure))
        if unchecked:
            note(unchecked)

    _check_margin(figure, series, measure, cited, problem, note)
    if (covers := _partial(series, period)) and same:
        note(f"{period} is not over: it covers {covers}. The answer must say so.")

    if series.seasonally_adjusted is not None and kind in "MQ":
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
        and kind in "MQ"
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

    label = series.partners[0] if series.partners else series.place
    wrong = None
    if figure.geography and (series.place or series.partners):
        fit = said_fits(figure.geography, series)
        if fit == "other":
            wrong = figure.geography
        elif fit == "unknown" and not unsure:
            unsure = (
                f"The value agrees, but the series is for {series.place}, and this "
                f"server cannot tell whether that is {figure.geography}."
            )
    else:
        wrong = question_misfit(series, question, others)
    if wrong:
        problem(
            "geography",
            f"The series is for {label}, not {wrong}.",
            f"Use the series for {wrong}, or label the figure and pass "
            f"geography={label!r}.",
        )

    asks, other_period = _check_period(period, series, question, cited_periods)
    newer = (
        latest
        if latest
        # A past version is asked for by its date, not for being the newest.
        and not series.release
        and period_end(period) == max(map(period_end, cited_periods))
        and period_end(latest) > period_end(period)
        else None
    )
    if other_period:
        problem(
            "period",
            f"The question asks for {other_period}, and this figure is for {period}.",
            f"Report {other_period}, or cite it too if {period} is there to compare.",
        )
    elif newer and (LATEST.search(question) or not asks):
        newest = _full(series, newer, measure)
        shown = ""
        if newest is not None:
            source = f"{_ours(series, newer)}, " if value_at(series, newer)[1] else ""
            shown = f" ({source}{_show_at(series, newer, newest, measure)})"
        if HISTORY.search(question) and not LATEST.search(question):
            note(f"There are figures up to {newer}{shown}.")
        else:
            problem(
                "newer_period",
                f"There are figures for a newer period: {newer}{shown}.",
                f"Report {newer}, or say why the answer uses {period}.",
            )

    seen = series.observations.get(period)
    if seen and seen.preliminary:
        note(f"{period} is preliminary. The answer must say so.")
    if series.note:
        note(series.note)
    if seen and seen.forecast:
        note(f"{period} is a forecast. The answer must say so.")
    if unsure and not problems:
        return Verdict([], [], unsure)
    return Verdict(problems, notes, None, _describe(figure.series_id or "", series))
