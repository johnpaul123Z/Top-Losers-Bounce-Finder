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


def test_call_exits_when_supertrend_flips_bearish():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.90,
        st_direction=-1.0,
        prev_st_direction=1.0,
        low=100.5,
        st_lower=99.0,
    )
    assert decision.action == "supertrend_exit"
    assert "flipped bearish" in decision.reason


def test_call_exits_when_price_tags_supertrend_lower():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.80,
        st_direction=1.0,
        prev_st_direction=1.0,
        low=98.5,
        st_lower=99.0,
    )
    assert decision.action == "supertrend_exit"
    assert "lower/support" in decision.reason


def test_put_exits_when_supertrend_flips_bullish():
    pos = OpenPosition(option_type="put", qty=2, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.50,
        st_direction=1.0,
        prev_st_direction=-1.0,
        high=101.0,
        st_upper=103.0,
    )
    assert decision.action == "supertrend_exit"
    assert "flipped bullish" in decision.reason


def test_put_exits_when_price_tags_supertrend_high():
    pos = OpenPosition(option_type="put", qty=2, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.50,
        st_direction=-1.0,
        prev_st_direction=-1.0,
        high=104.0,
        st_upper=103.0,
    )
    assert decision.action == "supertrend_exit"
    assert "high/resistance" in decision.reason


def test_call_entry_requires_bullish_supertrend():
    decision = _eval(
        position=None,
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=-1.0,
        prev_st_direction=-1.0,
    )
    assert decision.action == "hold"
    assert "Supertrend is not bullish" in decision.reason


def test_put_entry_requires_bearish_supertrend():
    decision = _eval(
        position=None,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=1.0,
        prev_st_direction=1.0,
    )
    assert decision.action == "hold"
    assert "Supertrend is not bearish" in decision.reason


def test_call_enters_when_ema_up_and_supertrend_bullish():
    decision = _eval(
        position=None,
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=1.0,
        prev_st_direction=1.0,
    )
    assert decision.action == "enter_call"
    assert "Supertrend bullish" in decision.reason


def test_put_enters_when_ema_down_and_supertrend_bearish():
    decision = _eval(
        position=None,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=-1.0,
        prev_st_direction=-1.0,
    )
    assert decision.action == "enter_put"
    assert "Supertrend bearish" in decision.reason
