"""Domain Abfrage: the total is rounded once, half up."""
import pytest

from app.domain.query import total


@pytest.mark.parametrize("weighted_sum, expected", [
    (0.36, 0), (0.5, 1), (2.5, 3), (20.49, 20), (None, None),
])
def test_total_is_rounded_once_half_up(weighted_sum, expected):
    assert total(weighted_sum) == expected
