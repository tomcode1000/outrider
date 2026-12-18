from datetime import date

from ledger.dates import days_between


def test_both_ends_are_counted():
    assert days_between(date(2026, 1, 1), date(2026, 1, 1)) == 1
    assert days_between(date(2026, 1, 1), date(2026, 1, 2)) == 2
    assert days_between(date(2026, 1, 1), date(2026, 1, 10)) == 10
