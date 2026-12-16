from options_bot.sizing import ladder_size, next_size, size_after_pnl


def test_ladder_starts_with_three_ones_then_two_twos():
    assert [ladder_size(i) for i in range(5)] == [1, 1, 1, 2, 2]


def test_ladder_repeats_each_size_three_times_through_20():
    assert [ladder_size(i) for i in range(5, 11)] == [3, 3, 3, 4, 4, 4]
    assert ladder_size(11) == 5
    assert ladder_size(10_000) == 20
    assert max(ladder_size(i) for i in range(200)) == 20


def test_loss_steps_the_ladder():
    assert next_size(1, last_was_loss=True, hit_take_profit=False, losses_today=0) == 1
    assert next_size(1, last_was_loss=True, hit_take_profit=False, losses_today=1) == 1
    assert next_size(1, last_was_loss=True, hit_take_profit=False, losses_today=2) == 2
    assert next_size(2, last_was_loss=True, hit_take_profit=False, losses_today=4) == 3


def test_take_profit_resets_to_the_first_rung():
    assert next_size(8, last_was_loss=False, hit_take_profit=True, losses_today=6) == 1
    assert next_size(4, last_was_loss=True, hit_take_profit=True, losses_today=6) == 1


def test_flat_result_does_not_step():
    assert next_size(3, last_was_loss=False, hit_take_profit=False, losses_today=5) == 3


def test_size_after_pnl_uses_the_same_ladder():
    assert size_after_pnl(1, -50.0, losses_today=2) == 2
    assert size_after_pnl(4, 100.0, losses_today=8) == 1
    assert size_after_pnl(4, 0.0, losses_today=8) == 4
    assert size_after_pnl(20, -1.0, losses_today=10_000, max_contracts=20) == 20
