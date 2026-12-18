from ledger.discounts import bulk_discount


def test_tiers_start_at_the_boundary():
    assert bulk_discount(9) == 0.0
    assert bulk_discount(10) == 10.0
    assert bulk_discount(49) == 10.0
    assert bulk_discount(50) == 20.0
