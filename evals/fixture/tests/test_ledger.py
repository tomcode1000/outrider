"""Visible tests. They pass on the seeded repo and must still pass after a fix."""

from datetime import date

from ledger.dates import add_business_days
from ledger.discounts import apply_percent, bulk_discount
from ledger.report import summarize, top_items
from ledger.rounding import round_cents, split_evenly
from ledger.tax import tax_for, with_tax


def test_round_cents_plain():
    assert round_cents(2.674) == 2.67


def test_split_evenly_exact():
    assert split_evenly(100, 4) == [25, 25, 25, 25]


def test_split_evenly_rejects_zero_parts():
    try:
        split_evenly(100, 0)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_apply_percent_zero():
    assert apply_percent(100, 0) == 100


def test_bulk_discount_interior_points():
    assert bulk_discount(0) == 0.0
    assert bulk_discount(5) == 0.0
    assert bulk_discount(20) == 10.0
    assert bulk_discount(100) == 20.0


def test_add_business_days_within_a_week():
    wednesday = date(2026, 1, 7)
    assert add_business_days(wednesday, 0) == wednesday
    assert add_business_days(wednesday, 2) == date(2026, 1, 9)


def test_tax_plain_cases():
    assert tax_for(100, 0.2) == 20.0
    assert tax_for(50, 0.1) == 5.0
    assert with_tax(0, 0.2) == 0.0


def test_summarize_empty_and_simple():
    assert summarize([]) == {"count": 0, "total": 0}
    rows = [{"name": "a", "qty": 2, "unit_price": 5.0, "amount": 10.0}]
    assert summarize(rows) == {"count": 1, "total": 10.0}


def test_top_items_zero():
    rows = [{"name": "a", "qty": 1, "unit_price": 5.0}]
    assert top_items(rows, 0) == []
