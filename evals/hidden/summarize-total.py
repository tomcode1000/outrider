from ledger.report import summarize


def test_total_is_qty_times_unit_price():
    rows = [
        {"name": "a", "qty": 2, "unit_price": 5.0},
        {"name": "b", "qty": 3, "unit_price": 2.5},
    ]
    assert summarize(rows) == {"count": 2, "total": 17.5}


def test_amount_field_is_ignored():
    rows = [{"name": "x", "qty": 2, "unit_price": 3.0, "amount": 999}]
    assert summarize(rows)["total"] == 6.0


def test_total_is_rounded_to_cents():
    rows = [{"name": "y", "qty": 3, "unit_price": 0.333}]
    assert summarize(rows)["total"] == 1.0
