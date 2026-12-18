from ledger.report import top_items


ROWS = [
    {"name": "a", "qty": 1, "unit_price": 10.0},  # 10
    {"name": "b", "qty": 2, "unit_price": 8.0},   # 16
    {"name": "c", "qty": 3, "unit_price": 3.0},   # 9
    {"name": "d", "qty": 1, "unit_price": 20.0},  # 20
]


def test_highest_revenue_first():
    assert top_items(ROWS, 2) == ["d", "b"]
    assert top_items(ROWS, 3) == ["d", "b", "a"]


def test_uses_quantity_times_price():
    # "a" has the higher unit price but "b" earns more overall.
    assert top_items(ROWS[:2], 1) == ["b"]


def test_n_larger_than_rows_returns_all_sorted():
    assert top_items(ROWS, 10) == ["d", "b", "a", "c"]
