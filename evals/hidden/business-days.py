from datetime import date

from ledger.dates import add_business_days


def test_skips_the_weekend():
    friday = date(2026, 1, 9)
    assert add_business_days(friday, 1) == date(2026, 1, 12)
    assert add_business_days(friday, 5) == date(2026, 1, 16)


def test_starting_on_a_weekend():
    saturday = date(2026, 1, 10)
    assert add_business_days(saturday, 1) == date(2026, 1, 12)


def test_zero_days_returns_the_same_date():
    assert add_business_days(date(2026, 1, 10), 0) == date(2026, 1, 10)
