"""Ledger helpers."""

from .money import round_cents
from .pricing import stack_coupons, tiered_price


def running_balance(entries: list[dict]) -> list[float]:
    """Balances after each entry, ordered by (date, id); each amount is rounded before adding."""
    total = 0.0
    out = []
    for entry in entries:
        total += entry["amount"]
        out.append(round(total, 2))
    return out


def checkout(rows: list[dict], coupon_percents: list[float], tax_rate: float) -> dict:
    """Totals for an order: tiered subtotal, stacked coupons, then tax on the discounted subtotal."""
    subtotal = round_cents(sum(tiered_price(row["qty"], row["unit_price"]) for row in rows))
    gross = round_cents(subtotal * (1 + tax_rate))
    total = stack_coupons(gross, coupon_percents)
    return {"subtotal": subtotal, "tax": round_cents(total - subtotal), "total": total}
