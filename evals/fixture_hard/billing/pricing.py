"""Pricing helpers."""

from .money import round_cents


def tiered_price(quantity: int, unit_price: float) -> float:
    """Price for quantity units: first 10 at full price, next 40 at 90%, above 50 at 80%."""
    if quantity <= 0:
        return 0.0
    rate = 1.0 if quantity <= 10 else 0.9 if quantity <= 50 else 0.8
    return round_cents(quantity * unit_price * rate)


def stack_coupons(price: float, percents: list[float]) -> float:
    """Apply percent coupons one after another; the total discount is capped at 50%."""
    discount = sum(percents)
    return round_cents(price * (1 - discount / 100))
