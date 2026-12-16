from options_bot.sizing import ladder_size, next_size, size_after_pnl


def test_ladder_doubles_each_loss_and_stops_at_20():
    assert [ladder_size(i) for i in range(6)] == [1, 2, 4, 8, 16, 20]
    assert ladder_size(10_000) == 20
    assert max(ladder_size(i) for i in range(300)) == 20


def test_loss_steps_the_ladder():
    assert next_size(1, last_was_loss=True, hit_take_profit=False, losses_today=0) == 2
    assert next_size(2, last_was_loss=True, hit_take_profit=False, losses_today=1) == 4
    assert next_size(4, last_was_loss=True, hit_take_profit=False, losses_today=2) == 8
    assert next_size(16, last_was_loss=True, hit_take_profit=False, losses_today=4) == 20
    assert next_size(20, last_was_loss=True, hit_take_profit=False, losses_today=5) == 20


def test_take_profit_resets_to_the_first_rung():
    assert next_size(8, last_was_loss=False, hit_take_profit=True, losses_today=6) == 1
    assert next_size(4, last_was_loss=True, hit_take_profit=True, losses_today=6) == 1


def test_flat_result_does_not_step():
    assert next_size(4, last_was_loss=False, hit_take_profit=False, losses_today=2) == 4


def test_size_after_pnl_uses_the_same_ladder():
    assert size_after_pnl(1, -50.0, losses_today=0) == 2
    assert size_after_pnl(4, 100.0, losses_today=8) == 1
    assert size_after_pnl(4, 0.0, losses_today=2) == 4
    assert size_after_pnl(20, -1.0, losses_today=10_000, max_contracts=20) == 20
