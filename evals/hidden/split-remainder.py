from ledger.rounding import split_evenly


def test_remainder_goes_to_earliest_shares():
    assert split_evenly(100, 3) == [34, 33, 33]


def test_two_leftover_cents():
    assert split_evenly(101, 3) == [34, 34, 33]


def test_sum_is_conserved():
    for total, parts in [(7, 5), (1, 4), (99, 10), (10, 1), (0, 3)]:
        shares = split_evenly(total, parts)
        assert sum(shares) == total
        assert len(shares) == parts
        assert max(shares) - min(shares) <= 1
