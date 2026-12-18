import pytest

from ledger.discounts import apply_percent


def test_percent_is_taken_off_the_price():
    assert apply_percent(50, 20) == 40.0
    assert apply_percent(100, 15) == 85.0
    assert apply_percent(0, 50) == 0.0
    # Within half a cent, so both a plain float result and a rounded one pass.
    assert apply_percent(19.99, 10) == pytest.approx(17.99, abs=0.005)
