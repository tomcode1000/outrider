from datetime import date

from billing.invoices import overdue_days


def test_zero_until_past_due():
    issue = date(2026, 1, 1)  # due 2026-01-31
    assert overdue_days(issue, date(2026, 1, 20)) == 0
    assert overdue_days(issue, date(2026, 1, 31)) == 0


def test_days_past_due():
    issue = date(2026, 1, 1)
    assert overdue_days(issue, date(2026, 2, 1)) == 1
    assert overdue_days(issue, date(2026, 2, 10)) == 10


def test_custom_terms():
    issue = date(2026, 3, 1)  # due 2026-03-16 with 15-day terms
    assert overdue_days(issue, date(2026, 3, 16), terms_days=15) == 0
    assert overdue_days(issue, date(2026, 3, 18), terms_days=15) == 2
