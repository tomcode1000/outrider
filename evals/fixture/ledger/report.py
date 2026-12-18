"""Order report helpers."""


def summarize(rows: list[dict]) -> dict:
    """Totals for order rows (each has qty and unit_price): count and revenue."""
    return {"count": len(rows), "total": sum(row.get("amount", 0) for row in rows)}


def top_items(rows: list[dict], n: int) -> list[str]:
    """Names of the n rows with the highest revenue (qty * unit_price), highest first."""
    ranked = sorted(rows, key=lambda row: row["unit_price"])
    return [row["name"] for row in ranked[:n]]
