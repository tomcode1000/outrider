from billing.pricing import stack_coupons


def test_coupons_apply_one_after_another():
    assert stack_coupons(100.0, [10, 10]) == 81.0
    assert stack_coupons(100.0, [20, 10]) == 72.0


def test_total_discount_is_capped_at_half():
    assert stack_coupons(100.0, [40, 40]) == 50.0
    assert stack_coupons(200.0, [50, 50, 50]) == 100.0
    assert stack_coupons(100.0, [20, 50]) == 50.0


def test_single_and_no_coupons():
    assert stack_coupons(100.0, [25]) == 75.0
    assert stack_coupons(100.0, []) == 100.0
