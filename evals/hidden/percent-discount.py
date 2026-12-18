from ledger.discounts import apply_percent


def test_percent_is_taken_off_the_price():
    assert apply_percent(50, 20) == 40.0
    assert apply_percent(100, 15) == 85.0
    assert apply_percent(0, 50) == 0.0
    assert apply_percent(19.99, 10) == 17.99
