from billing.invoices import prorate


def test_uses_actual_month_length_and_includes_start_day():
    assert prorate(300, 2026, 2, 15) == 150.0  # 14 of 28 days
    assert prorate(310, 2026, 1, 1) == 310.0  # all 31 days
    assert prorate(300, 2026, 4, 21) == 100.0  # 10 of 30 days
    assert prorate(300, 2026, 2, 28) == 10.71  # 1 of 28 days


def test_leap_year_february():
    assert prorate(290, 2028, 2, 15) == 150.0  # 15 of 29 days
