from ledger.tax import tax_for


def test_tax_is_rounded_half_up_to_cents():
    assert tax_for(10.0, 0.0825) == 0.83
    assert tax_for(19.99, 0.1) == 2.0
    assert tax_for(0.33, 0.05) == 0.02
    assert tax_for(100, 0.2) == 20.0
