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
    st = supertrend(high, low, close, period=7, multiplier=1.0)
    assert float(st["direction"].iloc[-1]) == 1.0
    assert float(st["supertrend"].iloc[-1]) <= float(close.iloc[-1])
    assert float(st["supertrend"].iloc[-1]) == float(st["lower"].iloc[-1])


def test_supertrend_flips_bearish_after_drop():
    up = [100 + i * 0.8 for i in range(30)]
    down = [up[-1] - i * 3.0 for i in range(1, 25)]
    close = pd.Series(up + down)
    high = close + 0.4
    low = close - 0.4
    st = supertrend(high, low, close, period=7, multiplier=1.0)
    assert float(st["direction"].iloc[-1]) == -1.0
    assert float(st["supertrend"].iloc[-1]) >= float(close.iloc[-1])


def test_supertrend_does_not_stop_a_losing_call_on_bearish_flip():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.90,
        st_direction=-1.0,
        prev_st_direction=1.0,
        low=100.5,
        st_lower=99.0,
    )
    assert decision.action == "hold"
    assert decision.action != "supertrend_exit"
    assert decision.action != "take_profit"


def test_supertrend_does_not_stop_a_losing_call_on_lower_tag():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.80,
        st_direction=1.0,
        prev_st_direction=1.0,
        low=98.5,
        st_lower=99.0,
    )
    assert decision.action == "hold"
    assert decision.action != "supertrend_exit"


def test_supertrend_does_not_stop_a_losing_put_on_bullish_flip():
    pos = OpenPosition(option_type="put", qty=2, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.50,
        st_direction=1.0,
        prev_st_direction=-1.0,
        high=101.0,
        st_upper=103.0,
    )
    assert decision.action == "hold"
    assert decision.action != "supertrend_exit"


def test_supertrend_does_not_stop_a_losing_put_on_high_tag():
    pos = OpenPosition(option_type="put", qty=2, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.50,
        st_direction=-1.0,
        prev_st_direction=-1.0,
        high=104.0,
        st_upper=103.0,
    )
    assert decision.action == "hold"
    assert decision.action != "supertrend_exit"


def test_winning_call_supertrend_flip_is_take_profit():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=3.50,
        st_direction=-1.0,
        prev_st_direction=1.0,
        low=100.5,
        st_lower=99.0,
    )
    assert decision.action == "take_profit"
    assert "Supertrend" in decision.reason
    assert "take-profit" in decision.reason


def test_winning_call_supertrend_lower_tag_is_take_profit():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=3.20,
        st_direction=1.0,
        prev_st_direction=1.0,
        low=98.5,
        st_lower=99.0,
    )
    assert decision.action == "take_profit"
    assert "lower/support" in decision.reason


def test_winning_put_supertrend_flip_is_take_profit():
    pos = OpenPosition(option_type="put", qty=2, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=3.50,
        st_direction=1.0,
        prev_st_direction=-1.0,
        high=101.0,
        st_upper=103.0,
    )
    assert decision.action == "take_profit"
    assert "flipped bullish" in decision.reason


def test_winning_put_supertrend_high_tag_is_take_profit():
    pos = OpenPosition(option_type="put", qty=2, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=3.50,
        st_direction=-1.0,
        prev_st_direction=-1.0,
        high=104.0,
        st_upper=103.0,
    )
    assert decision.action == "take_profit"
    assert "high/resistance" in decision.reason


def test_losing_ema_cross_takes_loss_even_if_supertrend_also_fires():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(
        position=pos,
        mark=1.40,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        st_direction=-1.0,
        prev_st_direction=1.0,
        low=100.5,
        st_lower=99.0,
    )
    assert decision.action == "flip_to_puts"
    assert decision.action != "supertrend_exit"
    assert decision.action != "take_profit"


def test_plus_100_without_supertrend_does_not_sell():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = _eval(position=pos, mark=3.00)
    assert decision.action == "hold"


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
