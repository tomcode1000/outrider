from billing.money import split_remainder


def test_leftovers_go_to_largest_remainders():
    assert split_remainder(10, [1, 1, 1, 1]) == [3, 3, 2, 2]
    assert split_remainder(7, [2, 1, 1]) == [3, 2, 2]


def test_ties_go_to_earlier_shares():
    assert split_remainder(5, [1, 1, 1]) == [2, 2, 1]
    assert split_remainder(1, [1, 1, 1]) == [1, 0, 0]


def test_sum_is_conserved():
    for total, weights in [(100, [1, 1, 1]), (101, [5, 3, 2]), (7, [1, 2, 4]), (13, [4, 1, 1, 2])]:
        shares = split_remainder(total, weights)
        assert sum(shares) == total
        assert len(shares) == len(weights)
