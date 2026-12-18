from options_bot.sizing import SIZE_GROWTH, build_ladder, grow_size, ladder_size, next_size, size_after_pnl


def test_growth_is_one_point_two_five():
    assert SIZE_GROWTH == 1.25
    assert grow_size(1) == 2
    assert grow_size(2) == 3
    assert grow_size(5) == 7
    assert grow_size(15) == 19


def test_ladder_grows_by_1_25_each_loss_with_no_cap():
    assert [ladder_size(i) for i in range(10)] == [1, 2, 3, 4, 5, 7, 9, 12, 15, 19]
    assert ladder_size(10) == 24


def test_ladder_follows_a_cap_when_one_is_set():
    assert build_ladder(20) == (1, 2, 3, 4, 5, 7, 9, 12, 15, 19, 20)
    assert build_ladder(17) == (1, 2, 3, 4, 5, 7, 9, 12, 15, 17)
    assert [ladder_size(i, 17) for i in range(10)] == [1, 2, 3, 4, 5, 7, 9, 12, 15, 17]
    assert ladder_size(10_000, 17) == 17


def test_loss_steps_the_ladder():
    assert next_size(1, last_was_loss=True, hit_take_profit=False, losses_today=0) == 2
    assert next_size(2, last_was_loss=True, hit_take_profit=False, losses_today=1) == 3
    assert next_size(5, last_was_loss=True, hit_take_profit=False, losses_today=4) == 7
    assert next_size(15, last_was_loss=True, hit_take_profit=False, losses_today=8) == 19
    assert next_size(19, last_was_loss=True, hit_take_profit=False, losses_today=9) == 24


def test_capped_loss_stays_at_the_cap():
    assert next_size(15, last_was_loss=True, hit_take_profit=False, losses_today=8, max_contracts=17) == 17
    assert next_size(17, last_was_loss=True, hit_take_profit=False, losses_today=9, max_contracts=17) == 17


def test_take_profit_resets_to_the_first_rung():
    assert next_size(8, last_was_loss=False, hit_take_profit=True, losses_today=6) == 1
    assert next_size(4, last_was_loss=True, hit_take_profit=True, losses_today=6) == 1


def test_flat_result_does_not_step():
    assert next_size(4, last_was_loss=False, hit_take_profit=False, losses_today=2) == 3


def test_size_after_pnl_uses_the_same_ladder():
    assert size_after_pnl(1, -50.0, losses_today=0) == 2
    assert size_after_pnl(15, -50.0, losses_today=8) == 19
    assert size_after_pnl(4, 100.0, losses_today=8) == 1
    assert size_after_pnl(3, 0.0, losses_today=2) == 3
    assert size_after_pnl(17, -1.0, losses_today=10_000, max_contracts=17) == 17
    assert size_after_pnl(30, -1.0, losses_today=10_000, max_contracts=30) == 30
    assert size_after_pnl(19, -1.0, losses_today=9, max_contracts=0) == 24
