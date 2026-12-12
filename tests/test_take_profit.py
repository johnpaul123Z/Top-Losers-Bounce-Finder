import pytest

from options_bot.config import BotConfig
from options_bot.strategy import OpenPosition, evaluate, position_pnl, take_profit_hit


def _eval(**kwargs):
    defaults = dict(
        prev_close=101.0,
        close=101.2,
        prev_ema=100.0,
        ema=100.1,
        low=100.5,
        high=101.5,
        st_direction=1.0,
        prev_st_direction=1.0,
        st_lower=99.0,
        st_upper=103.0,
        position=None,
        mark=None,
        size=1,
        cfg=BotConfig(),
    )
    defaults.update(kwargs)
    return evaluate(**defaults)


def test_take_profit_threshold():
    assert take_profit_hit(100.0, 100.0)
    assert take_profit_hit(100.01, 100.0)
    assert not take_profit_hit(99.99, 100.0)


def test_call_pnl_one_contract():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00, symbol="QQQ")
    assert position_pnl(pos, 3.00) == 100.0
    assert position_pnl(pos, 2.99) == pytest.approx(99.0)


def test_evaluate_does_not_exit_at_plus_100_by_default():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(position=pos, mark=3.00)
    assert decision.action != "take_profit"


def test_evaluate_never_exits_at_plus_100_even_when_flag_enabled():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(position=pos, mark=3.00, cfg=BotConfig(use_take_profit=True))
    assert decision.action == "hold"
    assert decision.action != "take_profit"


def test_evaluate_holds_at_plus_99():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(position=pos, mark=2.99, cfg=BotConfig(use_take_profit=True))
    assert decision.action != "take_profit"


def test_ema_does_not_take_profit_on_winning_call():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(
        position=pos,
        mark=3.50,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        cfg=BotConfig(use_take_profit=True),
    )
    assert decision.action == "hold"
    assert decision.action != "take_profit"
    assert decision.action != "flip_to_puts"


def test_supertrend_take_profit_beats_winning_ema_cross():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(
        position=pos,
        mark=3.50,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=-1.0,
        prev_st_direction=1.0,
    )
    assert decision.action == "take_profit"
    assert decision.action != "flip_to_puts"


def test_no_new_entries_after_profits_secured():
    decision = _eval(
        position=None,
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
        profits_secured=True,
    )
    assert decision.action == "hold"
    assert "profits secured" in decision.reason


def test_halt_does_not_block_supertrend_take_profit_exit():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(
        position=pos,
        mark=3.00,
        profits_secured=True,
        st_direction=-1.0,
        prev_st_direction=1.0,
    )
    assert decision.action == "take_profit"


def test_halt_blocks_losing_call_flip():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(
        position=pos,
        mark=1.40,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        st_lower=90.0,
        profits_secured=True,
    )
    assert decision.action != "flip_to_puts"
