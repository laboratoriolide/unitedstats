"""The unit a figure is written in, and the one its series and measure need."""

import re

from unitedstats.answer_check.schemas import CitedFigure, Measure

SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
SHORT_SCALES = {"mn": 1e6, "mln": 1e6, "bn": 1e9, "bln": 1e9, "tn": 1e12, "trn": 1e12}
# Hundredths of the unit the series is in.
HUNDREDTHS = re.compile(
    r"\bbasis points?\b|\bbps?\b|(?<!\bper )\bcents?\b", re.IGNORECASE
)
POINTS, PERCENT, INDEX, DOLLARS = "percentage points", "percent", "index", "dollars"
# In this order: "percentage points" also holds the word percent.
KINDS = {
    POINTS: re.compile(
        r"(percent(age)?|%)[- ]?(points?|pts?)\b|\bp\.?p\.?(?!\w)|\bppts?\b"
        r"|\bbasis points?\b|\bbps?\b",
        re.IGNORECASE,
    ),
    PERCENT: re.compile(r"per ?cent(?!ile)|%", re.IGNORECASE),
    INDEX: re.compile(r"\bindex", re.IGNORECASE),
    DOLLARS: re.compile(r"dollar|\$|\bcents?\b", re.IGNORECASE),
}
NAMES = {PERCENT: "a percent", INDEX: "an index"}


def scale_word(unit: str | None) -> float | None:
    """What the unit multiplies the number by: 1,000,000 for 'million jobs'."""
    text = unit or ""
    word = 0.01 if HUNDREDTHS.search(text) else 1.0
    for name, scale in (SCALES | SHORT_SCALES).items():
        # "per thousand" is a rate, not a scale.
        if re.search(rf"(?<!\bper )\b{name}s?\b", text, re.IGNORECASE):
            word *= scale
    return None if word == 1 else word


def multiplier(units: str | None) -> float:
    word = (units or "").lower().partition(" ")[0].removesuffix("s")
    return SCALES.get(word, 1.0)


def kind_of(unit: str) -> str | None:
    return next((k for k, pattern in KINDS.items() if pattern.search(unit)), None)


def written(figure: CitedFigure) -> str | None:
    """The kind of unit the answer gives, if it is one of KINDS."""
    # A sign may stand next to the number instead: '4.0%', '$84,780'.
    return kind_of(f"{figure.unit or ''} {figure.value}")


def needed(units: str | None, measure: Measure) -> str | None:
    """The unit the figure must have, or None if the series' own is not known."""
    if measure.startswith("percent"):
        return PERCENT
    if units is None:
        return None
    kind = kind_of(units)
    if kind == PERCENT and measure != "level":
        return POINTS
    return kind or units


def fits(figure: CitedFigure, units: str | None, measure: Measure) -> bool:
    said, need = written(figure), needed(units, measure)
    if need == PERCENT and measure == "level" and HUNDREDTHS.search(figure.unit or ""):
        return True  # A rate of 416 basis points is 4.16 percent.
    return said is None or need is None or said == need
