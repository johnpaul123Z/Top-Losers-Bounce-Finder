from options_bot.sizing import next_size, size_after_pnl


def test_add_three_after_loss():
    assert next_size(3, last_was_loss=True, hit_take_profit=False) == 6
    assert next_size(6, last_was_loss=True, hit_take_profit=False) == 9
    assert next_size(9, last_was_loss=True, hit_take_profit=False) == 12
    assert next_size(12, last_was_loss=True, hit_take_profit=False) == 15
    assert next_size(21, last_was_loss=True, hit_take_profit=False) == 24
    assert next_size(24, last_was_loss=True, hit_take_profit=False) == 25


def test_cap_at_max_twenty_five():
    assert next_size(25, last_was_loss=True, hit_take_profit=False) == 25
    assert next_size(24, last_was_loss=True, hit_take_profit=False, max_contracts=25) == 25


def test_cap_at_max_eight():
    assert next_size(8, last_was_loss=True, hit_take_profit=False, max_contracts=8) == 8
    assert next_size(6, last_was_loss=True, hit_take_profit=False, max_contracts=8) == 8


def test_reset_after_take_profit():
    assert next_size(8, last_was_loss=False, hit_take_profit=True, starting_contracts=1) == 1
    assert next_size(2, last_was_loss=False, hit_take_profit=True, starting_contracts=1) == 1
    assert next_size(12, last_was_loss=False, hit_take_profit=True) == 3


def test_take_profit_wins_over_loss_flag():
    assert next_size(9, last_was_loss=True, hit_take_profit=True) == 3


def test_small_winner_keeps_size():
    assert next_size(9, last_was_loss=False, hit_take_profit=False) == 9


def test_size_after_pnl():
    assert size_after_pnl(3, -50.0) == 6
    assert size_after_pnl(6, 100.0) == 3
    assert size_after_pnl(6, 99.0) == 6
    assert size_after_pnl(8, -1.0, max_contracts=8) == 8
