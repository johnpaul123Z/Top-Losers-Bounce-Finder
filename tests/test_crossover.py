from options_bot.signals import crossed_above, crossed_below, ema_cross_side


def test_crossed_above_from_below():
    assert crossed_above(prev_price=99.0, prev_line=100.0, price=101.0, line=100.5)


def test_crossed_above_from_equal():
    assert crossed_above(prev_price=100.0, prev_line=100.0, price=100.1, line=100.0)


def test_no_cross_when_already_above():
    assert not crossed_above(prev_price=101.0, prev_line=100.0, price=102.0, line=100.5)


def test_no_cross_when_only_touching():
    assert not crossed_above(prev_price=99.0, prev_line=100.0, price=100.0, line=100.0)


def test_crossed_below_from_above():
    assert crossed_below(prev_price=101.0, prev_line=100.0, price=99.0, line=100.0)


def test_ema_cross_side_above_and_below():
    assert ema_cross_side(99, 100, 101, 100) == "above"
    assert ema_cross_side(101, 100, 99, 100) == "below"
    assert ema_cross_side(101, 100, 102, 100) is None
    assert ema_cross_side(99, 100, 99.5, 100) is None
