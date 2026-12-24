from math import isfinite, sqrt
from typing import Literal

from fastmcp.tools import tool

from unitedstats.calc.schemas import DifferenceTest
from unitedstats.core.errors import InvalidInput

Confidence = Literal[90, 95, 99]
CRITICAL = {90: 1.645, 95: 1.96, 99: 2.576}
METHOD = (
    "Z test for two estimates from samples, as in the Census Bureau's Statistical "
    "Testing Tool: "
    "https://www.census.gov/programs-surveys/acs/guidance/statistical-testing-tool.html"
)


@tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def calc_difference_test(
    first_estimate: float,
    first_margin_of_error: float,
    second_estimate: float,
    second_margin_of_error: float,
    confidence_level: Confidence = 90,
    margins_confidence_level: Confidence = 90,
) -> DifferenceTest:
    """Test whether two survey estimates really differ, given their margins of error.

    Use it before saying that a survey figure rose, fell or is higher in one place
    than another. Give the earlier or base estimate first. Census margins of error are
    at the 90 percent level; set `margins_confidence_level` if yours are not. For an
    estimate that has no sampling error, give a margin of 0.
    Keywords: statistically significant, significance test, did it grow, change
    between years, compare two estimates, margin of error of a difference.
    """
    numbers = (
        first_estimate,
        first_margin_of_error,
        second_estimate,
        second_margin_of_error,
    )
    if not all(isfinite(n) for n in numbers):
        raise InvalidInput("Every estimate and margin of error must be a number.")
    # Census files mark a missing margin with a large negative code.
    if first_margin_of_error < 0 or second_margin_of_error < 0:
        raise InvalidInput(
            "A margin of error cannot be negative. If the file shows a code such as "
            "-555555555, read its meaning first."
        )
    if first_margin_of_error == second_margin_of_error == 0:
        raise InvalidInput("Neither estimate has sampling error: nothing to test.")

    difference = second_estimate - first_estimate
    standard_error = (
        sqrt(first_margin_of_error**2 + second_margin_of_error**2)
        / CRITICAL[margins_confidence_level]
    )
    z_score = difference / standard_error
    margin = standard_error * CRITICAL[confidence_level]
    significant = abs(z_score) > CRITICAL[confidence_level]
    size = f"{abs(difference):,.10g}"
    # Four significant digits, never written as 5.408e+04.
    around = f"{float(f'{margin:.4g}'):,.10g}"
    if significant:
        direction = "higher" if difference > 0 else "lower"
        conclusion = (
            f"The second estimate is {direction} by {size} (±{around}). The "
            f"difference is statistically significant at the {confidence_level} "
            "percent level."
        )
    else:
        conclusion = (
            f"The difference of {size} is within its margin of error (±{around}), "
            f"so it is not statistically significant at the {confidence_level} percent "
            "level. Do not report it as a rise or a fall. This does not show that the "
            "two are equal."
        )
    return DifferenceTest(
        difference=difference,
        margin_of_error=margin,
        percent_change=(
            100 * difference / abs(first_estimate) if first_estimate else None
        ),
        z_score=z_score,
        confidence_level=confidence_level,
        significant=significant,
        conclusion=conclusion,
        formula=(
            f"Z = (second - first) / sqrt(SE1² + SE2²), with SE = margin / "
            f"{CRITICAL[margins_confidence_level]}; significant when |Z| > "
            f"{CRITICAL[confidence_level]}"
        ),
        notes=[
            "This calculation is UnitedStats' own, not the agency's.",
            (
                "It assumes two separate samples. It does not suit overlapping 5-year "
                "periods or a place and a larger one that contains it. The income "
                "report's samples overlap between years, so where Census prints its "
                "own test of a change, use that one."
            ),
            "Estimates in dollars of different years also differ through inflation.",
        ],
        method=METHOD,
    )
