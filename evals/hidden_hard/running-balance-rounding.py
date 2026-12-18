from billing.ledger import running_balance


def test_each_amount_is_rounded_half_up_before_adding():
    entries = [
        {"id": 1, "date": "2026-01-01", "amount": 1.005},
        {"id": 2, "date": "2026-01-02", "amount": 1.005},
    ]
    assert running_balance(entries) == [1.01, 2.02]


def test_float_drift_does_not_show_up():
    entries = [{"id": i, "date": "2026-01-01", "amount": 0.1} for i in range(1, 11)]
    balances = running_balance(entries)
    assert balances[2] == 0.3
    assert balances[-1] == 1.0
