from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd

from options_bot.backtest import cap_yfinance_days, fixture_bars, format_report, load_bars, replay
from options_bot.config import BotConfig
from options_bot.option_model import (
    black_scholes,
    next_friday,
    option_mark,
    otm_strike,
    pick_expiration,
)
from options_bot.strategy import OpenPosition, evaluate

ET = ZoneInfo("America/New_York")


def _eval(pos, mark, **kwargs):
    base = dict(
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
        position=pos,
        mark=mark,
        size=1,
        cfg=BotConfig(),
    )
    base.update(kwargs)
    return evaluate(**base)


def test_otm_call_is_two_strikes_above_spot():
    assert otm_strike(500.4, "call", otm_steps=2) == 502.0
    assert otm_strike(500.4, "put", otm_steps=2) == 499.0


def test_friday_expiry_skips_0dte_after_cutoff():
    friday = datetime(2026, 12, 11, 15, 5, tzinfo=ET)
    assert pick_expiration(friday, zero_dte_cutoff_et="15:00") == date(2026, 12, 18)
    morning = datetime(2026, 12, 11, 9, 45, tzinfo=ET)
    assert pick_expiration(morning, zero_dte_cutoff_et="15:00") == date(2026, 12, 11)
    assert next_friday(date(2026, 12, 8)) == date(2026, 12, 11)


def test_black_scholes_call_increases_with_spot():
    low = black_scholes(500.0, 502.0, 0.01, 0.2, call=True)
    high = black_scholes(510.0, 502.0, 0.01, 0.2, call=True)
    assert high > low
    assert option_mark(
        500.0,
        "call",
        strike=502.0,
        now_et=datetime(2026, 12, 8, 10, 0, tzinfo=ET),
        expiration=date(2026, 12, 11),
        iv=0.2,
    ) >= 0.01


def test_yfinance_one_minute_days_are_capped_at_seven():
    assert cap_yfinance_days(30) == 7
    assert cap_yfinance_days(7) == 7
    assert cap_yfinance_days(1) == 1


def test_fixture_source_needs_no_network():
    bars, notes = load_bars("fixture", BotConfig())
    assert len(bars) > 200
    assert any("fixture" in n for n in notes)


def test_fixture_replay_uses_paper_rules():
    cfg = BotConfig()
    result = replay(fixture_bars(), cfg, source="fixture", iv=0.20)
    actions = [t.action for t in result.trades]
    assert "take_profit" in actions
    assert any(a in {"flip_to_puts", "flip_to_calls"} for a in actions)
    assert "supertrend_exit" not in actions
    assert "level_exit" not in actions
    report = format_report(result)
    assert "Take profit ONLY" in report
    assert "Live trading: **disabled**" in report
    assert "yfinance" in report


def test_replay_take_profit_only_on_winning_supertrend():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    winning_st = _eval(
        pos,
        3.50,
        st_direction=-1.0,
        prev_st_direction=1.0,
    )
    assert winning_st.action == "take_profit"
    losing_st = _eval(
        pos,
        1.40,
        st_direction=-1.0,
        prev_st_direction=1.0,
    )
    assert losing_st.action == "hold"


def test_replay_ema_stop_only_when_losing():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.0)
    winning_ema = _eval(
        pos,
        3.50,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
    )
    assert winning_ema.action == "hold"
    losing_ema = _eval(
        pos,
        1.40,
        prev_close=101.0,
        close=99.0,
        prev_ema=100.0,
        ema=100.0,
    )
    assert losing_ema.action == "flip_to_puts"
