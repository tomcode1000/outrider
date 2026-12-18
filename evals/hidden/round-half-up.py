from ledger.rounding import round_cents


def test_half_cent_rounds_up():
    assert round_cents(2.675) == 2.68
    assert round_cents(0.125) == 0.13
    assert round_cents(1.005) == 1.01


def test_other_values_unchanged():
    assert round_cents(2.674) == 2.67
    assert round_cents(10.0) == 10.0
