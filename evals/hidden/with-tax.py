from ledger.tax import with_tax


def test_tax_is_added_once():
    assert with_tax(100, 0.2) == 120.0
    assert with_tax(19.99, 0.1) == 21.99
    assert with_tax(0, 0.2) == 0.0
