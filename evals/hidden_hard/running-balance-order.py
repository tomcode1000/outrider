from billing.ledger import running_balance


def test_ordered_by_date_then_id():
    entries = [
        {"id": 2, "date": "2026-01-02", "amount": 5.0},
        {"id": 1, "date": "2026-01-01", "amount": 3.0},
    ]
    assert running_balance(entries) == [3.0, 8.0]


def test_same_date_ordered_by_id():
    entries = [
        {"id": 10, "date": "2026-01-01", "amount": 1.0},
        {"id": 2, "date": "2026-01-01", "amount": 2.0},
        {"id": 1, "date": "2026-01-03", "amount": 4.0},
    ]
    assert running_balance(entries) == [2.0, 3.0, 7.0]


def test_input_list_is_not_mutated():
    entries = [
        {"id": 2, "date": "2026-01-02", "amount": 5.0},
        {"id": 1, "date": "2026-01-01", "amount": 3.0},
    ]
    running_balance(entries)
    assert [e["id"] for e in entries] == [2, 1]
