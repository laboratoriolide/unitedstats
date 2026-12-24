import pytest

from unitedstats.calc.tools import calc_difference_test
from unitedstats.core.errors import InvalidInput


def test_ecuadorian_origin_did_not_change_significantly():
    result = calc_difference_test(1044023, 36540, 1068919, 39874)
    assert result.difference == 24896
    assert round(result.margin_of_error) == 54084
    assert not result.significant and "Do not report" in result.conclusion


def test_significant_difference():
    result = calc_difference_test(81604, 128, 84780, 215)
    assert result.significant and "higher by 3,176" in result.conclusion
    fall = calc_difference_test(84780, 215, 81604, 128)
    assert "lower by 3,176" in fall.conclusion and fall.z_score == -result.z_score


def test_confidence_levels():
    # Z is 1.8: past the limit at 90 percent (1.645), not at 95 (1.96).
    margin = 1.645 / 1.8 * 10
    assert calc_difference_test(100, margin, 110, 0).significant
    assert not calc_difference_test(100, margin, 110, 0, 95).significant
    # The same margin at the 95 percent level means a smaller standard error.
    assert calc_difference_test(100, margin, 110, 0, 95, 95).significant


def test_bad_margins():
    for margins in [(-555555555, 5), (0, 0), (float("nan"), 1)]:
        with pytest.raises(InvalidInput):
            calc_difference_test(1, margins[0], 2, margins[1])


def test_zero_base_has_no_percent_change():
    assert calc_difference_test(0, 1, 5, 1).percent_change is None
