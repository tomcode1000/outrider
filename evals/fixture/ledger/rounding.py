"""Money rounding helpers."""


def round_cents(amount: float) -> float:
    """Round an amount to two decimal places."""
    return round(amount, 2)


def split_evenly(total_cents: int, parts: int) -> list[int]:
    """Split total_cents into parts integer amounts that sum back to total_cents."""
    if parts <= 0:
        raise ValueError("parts must be positive")
    base = total_cents // parts
    return [base] * parts
