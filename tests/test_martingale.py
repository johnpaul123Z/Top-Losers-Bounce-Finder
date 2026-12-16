from options_bot.sizing import next_size, size_after_pnl


def test_add_one_after_loss():
    assert next_size(1, last_was_loss=True, hit_take_profit=False) == 2
    assert next_size(2, last_was_loss=True, hit_take_profit=False) == 3
    assert next_size(4, last_was_loss=True, hit_take_profit=False) == 5
    assert next_size(8, last_was_loss=True, hit_take_profit=False) == 9
    assert next_size(16, last_was_loss=True, hit_take_profit=False) == 17


def test_cap_at_max_twenty():
    assert next_size(20, last_was_loss=True, hit_take_profit=False) == 20
    assert next_size(16, last_was_loss=True, hit_take_profit=False, max_contracts=20) == 17


def test_cap_at_max_eight():
    assert next_size(8, last_was_loss=True, hit_take_profit=False, max_contracts=8) == 8
    assert next_size(4, last_was_loss=True, hit_take_profit=False, max_contracts=8) == 5


def test_reset_after_take_profit():
    assert next_size(8, last_was_loss=False, hit_take_profit=True) == 1
    assert next_size(2, last_was_loss=False, hit_take_profit=True, starting_contracts=1) == 1


def test_take_profit_wins_over_loss_flag():
    assert next_size(4, last_was_loss=True, hit_take_profit=True) == 1


def test_small_winner_keeps_size():
    assert next_size(4, last_was_loss=False, hit_take_profit=False) == 4


def test_zero_max_keeps_adding_one():
    assert next_size(16, last_was_loss=True, hit_take_profit=False, max_contracts=0) == 17
    assert next_size(32, last_was_loss=True, hit_take_profit=False, max_contracts=0) == 33
    assert size_after_pnl(16, -1.0, max_contracts=0) == 17


def test_size_after_pnl():
    assert size_after_pnl(1, -50.0) == 2
    assert size_after_pnl(2, 100.0) == 1
    assert size_after_pnl(2, 99.0) == 2
    assert size_after_pnl(8, -1.0, max_contracts=8) == 8
