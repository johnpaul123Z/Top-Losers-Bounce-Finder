from datetime import date

import pandas as pd

from options_bot.config import BotConfig
from options_bot.levels import in_entry_window, level_exit_reason, premarket_high_low
from options_bot.strategy import OpenPosition, evaluate


def test_opening_window_is_830_to_900_ct():
    open_bar = pd.Timestamp("2026-12-11 09:31", tz="America/New_York")
    late_bar = pd.Timestamp("2026-12-11 13:12", tz="America/New_York")
    assert in_entry_window(open_bar, "09:30", "10:00") is True
    assert in_entry_window(late_bar, "09:30", "10:00") is False


def test_premarket_high_low():
    idx = pd.date_range("2026-12-11 04:00", periods=6, freq="h", tz="America/New_York")
    bars = pd.DataFrame(
        {"high": [500, 510, 505, 508, 512, 520], "low": [498, 500, 499, 501, 502, 515]},
        index=idx,
    )
    # 04:00, 05:00, 06:00, 07:00, 08:00, 09:00 are premarket; 09:00 < 09:30.
    high, low = premarket_high_low(bars, date(2026, 12, 11))
    assert high == 520
    assert low == 498


def test_call_targets_premarket_high_from_below():
    why = level_exit_reason(
        "call", high=511.0, low=505.0, prev_close=508.0, premarket_high=510.0, premarket_low=500.0
    )
    assert why is not None
    assert "premarket high" in why
    assert "target" in why


def test_call_stops_at_premarket_low():
    why = level_exit_reason(
        "call", high=505.0, low=499.0, prev_close=504.0, premarket_high=510.0, premarket_low=500.0
    )
    assert "premarket low" in why
    assert "stop" in why


def test_already_above_premarket_high_does_not_target():
    why = level_exit_reason(
        "call", high=515.0, low=512.0, prev_close=513.0, premarket_high=510.0, premarket_low=500.0
    )
    assert why is None


def test_evaluate_level_exit_beats_ema_hold():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = evaluate(
        prev_close=508.0,
        close=510.5,
        prev_ema=500.0,
        ema=500.1,
        low=507.0,
        high=511.0,
        st_direction=1.0,
        prev_st_direction=1.0,
        st_lower=490.0,
        st_upper=520.0,
        position=pos,
        mark=2.10,
        size=1,
        cfg=BotConfig(first_cross_only=True, use_premarket_levels=True),
        premarket_high=510.0,
        premarket_low=500.0,
    )
    assert decision.action == "level_exit"


def test_default_config_does_not_sell_at_premarket_levels():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    decision = evaluate(
        prev_close=508.0,
        close=510.5,
        prev_ema=500.0,
        ema=500.1,
        low=507.0,
        high=511.0,
        st_direction=1.0,
        prev_st_direction=1.0,
        st_lower=490.0,
        st_upper=520.0,
        position=pos,
        mark=2.10,
        size=1,
        cfg=BotConfig(),
        premarket_high=510.0,
        premarket_low=500.0,
    )
    assert decision.action != "level_exit"


def test_late_cross_does_not_enter():
    decision = evaluate(
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
        low=98.8,
        high=101.0,
        st_direction=1.0,
        prev_st_direction=1.0,
        st_lower=95.0,
        st_upper=110.0,
        position=None,
        mark=None,
        size=1,
        cfg=BotConfig(first_cross_only=True),
        in_entry_window=False,
    )
    assert decision.action == "hold"
    assert "opening window" in decision.reason


def test_open_window_down_cross_buys_puts():
    decision = evaluate(
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
        low=98.8,
        high=101.0,
        st_direction=-1.0,
        prev_st_direction=-1.0,
        st_lower=95.0,
        st_upper=110.0,
        position=None,
        mark=None,
        size=1,
        cfg=BotConfig(first_cross_only=True),
        in_entry_window=True,
    )
    assert decision.action == "enter_put"
