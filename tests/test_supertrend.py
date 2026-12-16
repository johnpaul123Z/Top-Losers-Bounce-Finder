import pandas as pd

from options_bot.config import BotConfig
from options_bot.indicators import supertrend
from options_bot.strategy import OpenPosition, evaluate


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


def test_supertrend_follows_uptrend_from_below():
    n = 40
    close = pd.Series([100 + i * 0.5 for i in range(n)])
    high = close + 0.3
    low = close - 0.3
    st = supertrend(high, low, close, period=10, multiplier=3.0)
    assert float(st["direction"].iloc[-1]) == 1.0
    assert float(st["supertrend"].iloc[-1]) <= float(close.iloc[-1])
    assert float(st["supertrend"].iloc[-1]) == float(st["lower"].iloc[-1])


def test_supertrend_flips_bearish_after_drop():
    up = [100 + i * 0.8 for i in range(30)]
    down = [up[-1] - i * 3.0 for i in range(1, 25)]
    close = pd.Series(up + down)
    high = close + 0.4
    low = close - 0.4
    st = supertrend(high, low, close, period=10, multiplier=3.0)
    assert float(st["direction"].iloc[-1]) == -1.0
    assert float(st["supertrend"].iloc[-1]) >= float(close.iloc[-1])


def test_supertrend_flip_does_not_sell():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.90,
        st_direction=-1.0,
        prev_st_direction=1.0,
        low=98.5,
        st_lower=99.0,
    )
    assert decision.action == "hold"


def test_call_sells_when_close_crosses_below_5_ema():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=2.40,
        prev_close=101.0,
        close=100.4,
        prev_ema=99.0,
        ema=99.1,
        prev_ema_fast=100.8,
        ema_fast=100.6,
    )
    assert decision.action == "signal_exit"
    assert "5 EMA" in decision.reason


def test_put_sells_when_close_crosses_above_5_ema():
    pos = OpenPosition(option_type="put", qty=2, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.50,
        prev_close=99.0,
        close=100.4,
        prev_ema=102.0,
        ema=101.8,
        prev_ema_fast=100.0,
        ema_fast=100.2,
    )
    assert decision.action == "signal_exit"
    assert "5 EMA" in decision.reason


def test_5_ema_cross_with_200_cross_buys_the_other_side():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.40,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        prev_ema_fast=100.5,
        ema_fast=99.4,
        cfg=BotConfig(starting_contracts=1),
    )
    assert decision.action == "flip_to_puts"
    assert decision.qty == 2


def test_supertrend_is_not_an_entry_filter():
    decision = _eval(
        position=None,
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=-1.0,
        prev_st_direction=-1.0,
    )
    assert decision.action == "enter_call"


def test_put_enters_on_ema_down_even_if_supertrend_is_bullish():
    decision = _eval(
        position=None,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=1.0,
        prev_st_direction=1.0,
    )
    assert decision.action == "enter_put"
