"""Sums and shares of ACS estimates, with the margin of error Census's formulas give."""

import re
from math import sqrt
from typing import NamedTuple

from fastmcp.tools import tool

from unitedstats.calc.schemas import CombinedEstimate, SurveyEstimate, SurveyInput
from unitedstats.census import acs
from unitedstats.census.schemas import AcsResult, Dataset
from unitedstats.core.errors import InvalidInput, NotFound

HANDBOOK = (
    "Census Bureau, Understanding and Using American Community Survey Data, chapter 8: "
    "https://www.census.gov/content/dam/Census/library/publications/2018/acs/"
    "acs_general_handbook_2018_ch08.pdf"
)
NOT_ADDITIVE = re.compile(
    r"\b(median|mean|average|per capita|gini|quintiles?|shares?)\b", re.IGNORECASE
)
SUM = "margin of a sum = sqrt(MOE1² + MOE2² + ...)"
SHARE = "margin of a share P = X / Y: sqrt(MOE_X² - P² × MOE_Y²) / Y"
RATIO = "margin of a ratio R = X / Y: sqrt(MOE_X² + R² × MOE_Y²) / Y"
# Census asks for the fewest estimates possible: the error of its formula grows.
MANY = 4


class Side(NamedTuple):
    total: SurveyEstimate
    inputs: list[SurveyInput]
    warnings: list[str]


def add_up(estimates: list[SurveyEstimate]) -> SurveyEstimate:
    """The sum. Of the estimates of zero, only the largest margin counts."""
    margins = [e.margin_of_error for e in estimates]
    known = [m for m in margins if m is not None]
    total = sum(e.estimate for e in estimates)
    if len(known) < len(margins):
        return SurveyEstimate(estimate=total, margin_of_error=None)
    zeros = [e.margin_of_error or 0 for e in estimates if e.estimate == 0]
    counted = [e.margin_of_error or 0 for e in estimates if e.estimate != 0]
    counted.append(max(zeros, default=0))
    return SurveyEstimate(
        estimate=total, margin_of_error=sqrt(sum(m**2 for m in counted))
    )


def divide(
    top: SurveyEstimate, bottom: SurveyEstimate, part: bool
) -> tuple[SurveyEstimate, bool]:
    """The ratio, and whether the formula for shares was used."""
    if bottom.estimate == 0:
        raise InvalidInput("The estimate to divide by is zero.")
    ratio = top.estimate / bottom.estimate
    if part and not 0 <= ratio <= 1:
        raise InvalidInput(
            "The first sum is larger than what it is divided by, so it is not a part "
            "of it. Check the variables, or set is_share to false."
        )
    if top.margin_of_error is None or bottom.margin_of_error is None:
        return SurveyEstimate(estimate=ratio, margin_of_error=None), part
    above, below = top.margin_of_error**2, (ratio * bottom.margin_of_error) ** 2
    # Census: when the root would be of a negative number, use the ratio's formula.
    share = part and above >= below
    root = sqrt(above - below if share else above + below)
    return (
        SurveyEstimate(estimate=ratio, margin_of_error=root / abs(bottom.estimate)),
        share,
    )


def _refuse_double_counting(result: AcsResult) -> None:
    levels = {o.geo_id[:3] for o in result.observations}
    if len(levels) > 1:
        raise InvalidInput(
            "The places are of different levels, such as a state and a county, so one "
            "may hold another and people would count twice. Add places of one level."
        )
    lines = result.variables
    for line in lines:
        for other in lines:
            same_table = line.variable.split("_")[0] == other.variable.split("_")[0]
            if same_table and other.label.startswith(f"{line.label} > "):
                raise InvalidInput(
                    f"{line.variable} ({line.label}) already includes "
                    f"{other.variable} ({other.label}). Leave one out."
                )
    if len(result.observations) > 1:
        for line in lines:
            if NOT_ADDITIVE.search(f"{line.title} {line.label}"):
                raise InvalidInput(
                    f"{line.variable} is a median, an average or a share ({line.title})"
                    ", which cannot be added up. Add the counts behind it instead."
                )


async def _side(
    variables: list[str], geographies: list[str], year: int, dataset: Dataset
) -> tuple[Side, AcsResult]:
    whole = [table for table, line in acs.read_variables(variables) if line is None]
    if whole:
        raise InvalidInput(
            f"Name the lines to add, such as {whole[0]}_001, not the whole table."
        )
    result = await acs.get_acs(variables, geographies, [year], dataset)
    _refuse_double_counting(result)
    labels = {line.variable: line.label for line in result.variables}
    inputs, warnings = [], []
    for o in result.observations:
        if o.estimate is None:
            raise NotFound(
                f"There is no estimate of {o.variable} for {o.geography}: {o.note} A "
                "sum without it would be too low."
            )
        margin = o.margin_of_error
        if margin is None and o.note == acs.CONTROLLED_NOTE:
            margin = 0
        elif margin is None:
            warnings.append(
                f"{o.variable} for {o.geography} has no margin of error, so the result "
                f"has none either. {o.note or ''}".strip()
            )
        inputs.append(
            SurveyInput(
                variable=o.variable,
                label=labels[o.variable],
                geography=o.geography,
                geo_id=o.geo_id,
                estimate=o.estimate,
                margin_of_error=margin,
            )
        )
    total = add_up([SurveyEstimate(**i.model_dump()) for i in inputs])
    return Side(total, inputs, warnings), result


@tool(annotations={"readOnlyHint": True})
async def calc_acs_total(
    variables: list[str],
    geographies: list[str],
    year: int | None = None,
    dataset: Dataset = "1-year",
    of_variables: list[str] | None = None,
    of_geographies: list[str] | None = None,
    is_share: bool = True,
) -> CombinedEstimate:
    """Add up ACS estimates over places or lines, or divide them, with the margin of error.

    It reads every estimate from Census, adds `variables` over all the `geographies`,
    and works out the margin with Census's own formula. To get a percent or a ratio,
    give the lines to divide by in `of_variables`: they are added up over
    `of_geographies`, or over the same places. Set `is_share` to false when the first
    group is not part of the second, as in men per woman. Variables and places are
    written as in census_get_acs. Counties under 65,000 people need the '5-year' dataset.
    Keywords: combine counties, sum of counties, combined margin of error, aggregate
    estimates, poverty rate of several counties, percentage, share, proportion.
    """
    if of_geographies and not of_variables:
        raise InvalidInput("of_geographies needs of_variables.")
    year = year or await acs.latest_year(dataset)
    top, result = await _side(variables, geographies, year, dataset)
    bottom, ratio, share = None, None, False
    citations, provenance = list(result.citations), list(result.provenance)
    formulas = [SUM] if len(top.inputs) > 1 else []
    if of_variables:
        bottom, divisor = await _side(
            of_variables, of_geographies or geographies, year, dataset
        )
        if len(bottom.inputs) > 1 and SUM not in formulas:
            formulas.append(SUM)
        ratio, share = divide(top.total, bottom.total, is_share)
        formulas.append(SHARE if share else RATIO)
        citations += divisor.citations
        provenance += divisor.provenance
    elif len(top.inputs) == 1:
        raise InvalidInput(
            "That is one estimate, so there is nothing to add. census_get_acs has its "
            "margin of error."
        )

    notes = [
        "This calculation is UnitedStats' own, with the Census Bureau's formula.",
        (
            "The margin is approximate: the formula assumes the estimates are not "
            "related. If Census publishes the total itself, use that figure."
        ),
        (
            "To compare the result with another, pass both with their margins to "
            "calc_difference_test."
        ),
    ]
    warnings = top.warnings + (bottom.warnings if bottom else [])
    if of_variables and is_share and not share:
        notes.append(
            "The formula for shares would take the root of a negative number, so the "
            "one for ratios was used, as Census advises."
        )
    if max(len(top.inputs), len(bottom.inputs) if bottom else 0) > MANY:
        warnings.append(
            "The sum has many estimates, and the error of the formula grows with each. "
            "Census advises using the fewest possible."
        )
    if len({v.split("_")[0] for v in (line.variable for line in result.variables)}) > 1:
        warnings.append(
            "The lines come from different tables. Check that nobody is in two of them."
        )
    return CombinedEstimate(
        dataset=dataset,
        period=result.observations[0].period,
        total=top.total,
        divided_by=bottom.total if bottom else None,
        ratio=ratio,
        confidence_level=90,
        formula="; ".join(formulas),
        method=HANDBOOK,
        inputs=top.inputs,
        of_inputs=bottom.inputs if bottom else [],
        notes=notes,
        warnings=warnings,
        citations=list(dict.fromkeys(citations)),
        provenance=list({p.url: p for p in provenance}.values()),
    )
