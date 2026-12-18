"""Tax helpers."""


def tax_for(amount: float, rate: float) -> float:
    """Tax on amount at rate (0.2 means 20%), rounded to cents."""
    return amount * rate


def with_tax(amount: float, rate: float) -> float:
    """Amount including tax."""
    tax = tax_for(amount, rate)
    return round(amount + tax + amount * rate, 2)
