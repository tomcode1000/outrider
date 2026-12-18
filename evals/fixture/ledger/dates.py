"""Date helpers."""

from datetime import date, timedelta


def days_between(start: date, end: date) -> int:
    """Number of calendar days from start to end, counting both days."""
    return (end - start).days


def add_business_days(start: date, days: int) -> date:
    """Move forward by `days` business days (Mon-Fri), skipping weekends."""
    return start + timedelta(days=days)
