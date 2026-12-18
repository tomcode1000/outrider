"""Money helpers."""

from decimal import Decimal, ROUND_HALF_UP


def round_cents(amount: float) -> float:
    """Round an amount half up to two decimal places."""
    return float(Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def split_remainder(total_cents: int, weights: list[int]) -> list[int]:
    """Split total_cents in proportion to weights; the shares sum to total_cents."""
    if not weights or any(w < 0 for w in weights) or sum(weights) == 0:
        raise ValueError("weights must be positive")
    total_weight = sum(weights)
    shares = [total_cents * w // total_weight for w in weights]
    remainder = total_cents - sum(shares)
    for i in range(remainder):
        shares[i] += 1
    return shares
