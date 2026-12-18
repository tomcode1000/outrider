"""Discount helpers."""


def apply_percent(price: float, percent: float) -> float:
    """Return price after a percent discount (20 means 20% off)."""
    return price - percent


def bulk_discount(quantity: int) -> float:
    """Percent discount for a quantity: 10% for 10-49 units, 20% for 50 or more."""
    if quantity > 50:
        return 20.0
    if quantity > 10:
        return 10.0
    return 0.0
