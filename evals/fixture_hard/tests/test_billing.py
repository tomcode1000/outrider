"""Visible tests. They pass on the seeded repo and must still pass after a fix."""

from datetime import date

from billing.invoices import due_date
from billing.ledger import checkout, running_balance
from billing.money import round_cents, split_remainder
from billing.pricing import stack_coupons, tiered_price


def test_round_cents_half_up():
    assert round_cents(2.675) == 2.68


def test_split_remainder_even():
    assert split_remainder(100, [1, 1]) == [50, 50]
    assert split_remainder(0, [1, 3]) == [0, 0]


def test_split_remainder_rejects_bad_weights():
    for weights in ([], [0, 0], [-1, 2]):
        try:
            split_remainder(10, weights)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {weights}")


def test_tiered_price_small_orders():
    assert tiered_price(0, 5.0) == 0.0
    assert tiered_price(-3, 5.0) == 0.0
    assert tiered_price(5, 2.0) == 10.0
    assert tiered_price(10, 1.0) == 10.0


def test_stack_coupons_single_and_none():
    assert stack_coupons(100.0, []) == 100.0
    assert stack_coupons(100.0, [10]) == 90.0


def test_due_date():
    assert due_date(date(2026, 1, 1)) == date(2026, 1, 31)
    assert due_date(date(2026, 1, 1), terms_days=15) == date(2026, 1, 16)


def test_running_balance_trivial():
    assert running_balance([]) == []
    assert running_balance([{"id": 1, "date": "2026-01-01", "amount": 5.0}]) == [5.0]


def test_checkout_empty_and_plain():
    assert checkout([], [], 0.1) == {"subtotal": 0.0, "tax": 0.0, "total": 0.0}
    plain = checkout([{"qty": 5, "unit_price": 2.0}], [], 0.0)
    assert plain == {"subtotal": 10.0, "tax": 0.0, "total": 10.0}
