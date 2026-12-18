from billing.pricing import tiered_price


def test_tiers_are_marginal():
    assert tiered_price(11, 1.0) == 10.9
    assert tiered_price(50, 1.0) == 46.0
    assert tiered_price(60, 1.0) == 54.0


def test_above_fifty_and_fractional_prices():
    assert tiered_price(100, 1.0) == 86.0
    assert tiered_price(12, 2.5) == 29.5
