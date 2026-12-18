from billing.ledger import checkout


def test_coupons_apply_before_tax():
    rows = [{"qty": 1, "unit_price": 100.0}]
    assert checkout(rows, [10, 10], 0.1) == {"subtotal": 100.0, "tax": 8.1, "total": 89.1}


def test_tiered_subtotal_flows_through():
    rows = [{"qty": 60, "unit_price": 1.0}]
    assert checkout(rows, [], 0.0) == {"subtotal": 54.0, "tax": 0.0, "total": 54.0}


def test_coupon_cap_and_tax():
    rows = [{"qty": 2, "unit_price": 50.0}]
    assert checkout(rows, [40, 40], 0.2) == {"subtotal": 100.0, "tax": 10.0, "total": 60.0}
