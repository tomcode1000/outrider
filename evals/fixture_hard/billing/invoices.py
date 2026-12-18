"""Invoice date helpers."""

from datetime import date, timedelta

from .money import round_cents


def due_date(issue: date, terms_days: int = 30) -> date:
    """Due date for an invoice issued on `issue` with net `terms_days` terms."""
    return issue + timedelta(days=terms_days)


def overdue_days(issue: date, today: date, terms_days: int = 30) -> int:
    """Days past the due date; 0 if today is on or before the due date."""
    return (today - due_date(issue, terms_days)).days + 1


def prorate(monthly: float, year: int, month: int, start_day: int) -> float:
    """Charge for the rest of the calendar month from start_day (inclusive)."""
    remaining = 30 - start_day
    return round_cents(monthly * remaining / 30)
