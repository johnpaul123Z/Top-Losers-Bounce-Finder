import pandas as pd

from options_bot.config import BotConfig
from options_bot.signals import had_prior_session_ema_cross, had_prior_session_ema_up_cross
from options_bot.strategy import OpenPosition, evaluate


def _eval(**kwargs):
    base = dict(
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        low=98.8,
        high=101.0,
        st_direction=1.0,
        prev_st_direction=1.0,
        st_lower=95.0,
        st_upper=110.0,
        size=1,
        cfg=BotConfig(first_cross_only=True),
    )
    base.update(kwargs)
    return evaluate(**base)


def test_losing_call_reverses_to_puts_on_ema_down():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00, symbol="QQQcall")
    decision = _eval(position=pos, mark=1.40)
    assert decision.action == "flip_to_puts"
    assert decision.option_type == "put"
    assert decision.qty == 2


def test_winning_call_does_not_sell_on_ema_down():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
    decision = _eval(position=pos, mark=2.50)
    assert decision.action == "hold"
    assert decision.action != "take_profit"


def test_winning_put_does_not_sell_on_ema_up():
    pos = OpenPosition(option_type="put", qty=1, entry_price=2.00)
    decision = _eval(
        position=pos,
        mark=2.50,
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
    )
    assert decision.action == "hold"
    assert decision.action != "take_profit"
    assert decision.action != "flip_to_calls"


def test_losing_put_reverses_to_calls_on_ema_up():
    pos = OpenPosition(option_type="put", qty=1, entry_price=2.00)
    decision = _eval(
        position=pos,
        mark=1.40,
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
    )
    assert decision.action == "flip_to_calls"
    assert decision.option_type == "call"
    assert decision.qty == 2


def test_first_cross_blocks_later_entry():
    decision = _eval(
        position=None,
        mark=None,
        prev_close=99.0,
        close=101.0,
        allow_new_entry=False,
    )
    assert decision.action == "hold"
    assert "first EMA cross" in decision.reason


def test_first_cross_still_enters_on_first_up_cross():
    decision = _eval(
        position=None,
        mark=None,
        prev_close=99.0,
        close=101.0,
        allow_new_entry=True,
    )
    assert decision.action == "enter_call"
    assert decision.qty == 1


def test_had_prior_session_ema_up_cross():
    idx = pd.date_range("2026-12-11 09:31", periods=4, freq="min", tz="America/New_York")
    frame = pd.DataFrame(
        {
            "close": [99.0, 101.0, 100.5, 101.2],
            "ema": [100.0, 100.0, 100.0, 100.0],
        },
        index=idx,
    )
    assert had_prior_session_ema_up_cross(frame) is True

    later_only = pd.DataFrame(
        {
            "close": [99.0, 99.2, 99.4, 101.0],
            "ema": [100.0, 100.0, 100.0, 100.0],
        },
        index=idx,
    )
    assert had_prior_session_ema_up_cross(later_only) is False


def test_unconfirmed_prior_cross_does_not_burn_the_day():
    idx = pd.date_range("2026-12-11 09:31", periods=4, freq="min", tz="America/New_York")
    frame = pd.DataFrame(
        {
            "close": [99.0, 101.0, 100.5, 101.2],
            "ema": [100.0, 100.0, 100.0, 100.0],
            "direction": [-1.0, -1.0, 1.0, 1.0],
        },
        index=idx,
    )
    assert had_prior_session_ema_cross(frame, require_supertrend_agree=True) is False
    assert had_prior_session_ema_cross(frame, require_supertrend_agree=False) is True
