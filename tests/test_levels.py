from datetime import date, datetime, timezone

import pandas as pd

from options_bot.broker import clean_isolated_prints, merge_session_bars, minute_history_start
from options_bot.config import BotConfig
from options_bot.levels import in_entry_window, is_session_flatten, level_exit_reason, premarket_high_low
from options_bot.strategy import OpenPosition, evaluate


def test_entry_window_is_open_through_the_close():
    open_bar = pd.Timestamp("2026-12-11 09:31", tz="America/New_York")
    afternoon = pd.Timestamp("2026-12-11 13:12", tz="America/New_York")
    last_rth = pd.Timestamp("2026-12-11 15:59", tz="America/New_York")
    after_close = pd.Timestamp("2026-12-11 16:00", tz="America/New_York")
    assert in_entry_window(open_bar, "09:30", "16:00") is True
    assert in_entry_window(afternoon, "09:30", "16:00") is True
    assert in_entry_window(last_rth, "09:30", "16:00") is True
    assert in_entry_window(after_close, "09:30", "16:00") is False
    assert is_session_flatten(open_bar) is False
    assert is_session_flatten(afternoon) is False
    assert is_session_flatten(last_rth) is True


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


def test_after_the_close_does_not_enter():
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
        cfg=BotConfig(),
        in_entry_window=False,
    )
    assert decision.action == "hold"
    assert "regular hours" in decision.reason


def test_afternoon_cross_can_enter():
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
        cfg=BotConfig(),
        in_entry_window=True,
    )
    assert decision.action == "enter_call"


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


def test_session_flatten_closes_and_does_not_reverse():
    pos = OpenPosition(option_type="call", qty=2, entry_price=2.00)
    decision = evaluate(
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
        position=pos,
        mark=1.40,
        size=2,
        cfg=BotConfig(),
        session_flatten=True,
    )
    assert decision.action == "session_exit"
    assert decision.qty == 2


def test_session_flatten_blocks_new_entries():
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
        cfg=BotConfig(),
        in_entry_window=True,
        session_flatten=True,
    )
    assert decision.action == "hold"
    assert "overnight" in decision.reason


def test_monday_morning_lookback_includes_friday():
    # 9:30 AM CT Monday. A 1,000-clock-minute lookback would start on Sunday.
    now = datetime(2026, 12, 14, 15, 30, tzinfo=timezone.utc)
    start = minute_history_start(now, ema_length=200, bar_lookback_minutes=500)
    friday_open = datetime(2026, 12, 12, 14, 30, tzinfo=timezone.utc)
    assert start <= friday_open


def test_extended_bars_stay_in_the_series_and_live_minutes_append():
    idx = pd.to_datetime(
        ["2026-12-16 08:00", "2026-12-16 14:30"],
        utc=True,
    )
    sip = pd.DataFrame(
        {"open": [630.0, 634.0], "high": [631.0, 635.0], "low": [629.0, 633.0], "close": [630.5, 634.2], "volume": [1, 1]},
        index=idx,
    )
    boats = pd.DataFrame(
        {"open": [628.0], "high": [629.0], "low": [627.0], "close": [628.4], "volume": [1]},
        index=pd.to_datetime(["2026-12-16 01:00"], utc=True),
    )
    iex = pd.DataFrame(
        {
            "open": [634.0, 635.0],
            "high": [635.0, 636.0],
            "low": [633.0, 634.0],
            "close": [634.9, 635.5],
            "volume": [1, 1],
        },
        index=pd.to_datetime(["2026-12-16 14:30", "2026-12-16 14:50"], utc=True),
    )
    merged = merge_session_bars(sip, boats, iex)
    assert list(merged.index) == sorted(list(merged.index))
    assert pd.Timestamp("2026-12-16 01:00", tz="UTC") in merged.index
    assert pd.Timestamp("2026-12-16 08:00", tz="UTC") in merged.index
    # The overlapping 14:30 bar keeps the SIP price. IEX only adds newer minutes.
    assert merged.loc[pd.Timestamp("2026-12-16 14:30", tz="UTC"), "close"] == 634.2
    assert merged.loc[pd.Timestamp("2026-12-16 14:50", tz="UTC"), "close"] == 635.5


def test_thin_premarket_wick_does_not_survive():
    idx = pd.to_datetime(
        ["2026-12-16 13:49", "2026-12-16 13:50", "2026-12-16 13:51"],
        utc=True,
    )
    bars = pd.DataFrame(
        {
            "open": [634.84, 626.53, 634.90],
            "high": [634.95, 634.93, 634.92],
            "low": [634.76, 626.53, 634.68],
            "close": [634.85, 634.85, 634.68],
            "volume": [2352, 1524, 1662],
        },
        index=idx,
    )
    cleaned = clean_isolated_prints(bars)
    bar = cleaned.iloc[1]
    assert bar["close"] == 634.85
    assert bar["open"] == 634.85
    assert bar["low"] >= 634.68
    assert bar["high"] <= 634.93


def test_clean_isolated_prints_accepts_read_only_values():
    idx = pd.to_datetime(
        ["2026-12-16 13:49", "2026-12-16 13:50", "2026-12-16 13:51"],
        utc=True,
    )
    bars = pd.DataFrame(
        {
            "open": [634.84, 626.53, 634.90],
            "high": [634.95, 634.93, 634.92],
            "low": [634.76, 626.53, 634.68],
            "close": [634.85, 634.85, 634.68],
            "volume": [2352, 1524, 1662],
        },
        index=idx,
    )
    for column in ("open", "high", "low", "close", "volume"):
        values = bars[column].to_numpy(dtype=float)
        values.setflags(write=False)
        bars[column] = values
    cleaned = clean_isolated_prints(bars)
    assert cleaned.iloc[1]["open"] == 634.85
