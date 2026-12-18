from options_bot.config import BotConfig
from options_bot.signals import next_open_ema_entry
from options_bot.strategy import evaluate


def _eval(**kwargs):
    defaults = dict(
        prev_close=100.4,
        close=100.6,
        prev_ema=100.0,
        ema=100.05,
        low=100.2,
        high=100.8,
        open=100.3,
        prev_open=100.5,
        prev_high=100.7,
        prev_low=99.9,
        prev2_close=100.6,
        prev2_ema=100.0,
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


def test_bounce_next_open_above_buys_calls():
    decision = _eval()
    assert decision.action == "enter_call"
    assert "bounce" in decision.reason
    assert decision.signals.get("ema_open_confirm") == "call"


def test_rejection_next_open_below_buys_puts():
    decision = _eval(
        prev_open=99.6,
        prev_high=100.15,
        prev_low=99.4,
        prev_close=99.7,
        prev2_close=99.5,
        open=99.8,
        close=99.6,
        high=99.9,
        low=99.4,
        st_direction=-1.0,
        prev_st_direction=-1.0,
    )
    assert decision.action == "enter_put"
    assert "rejection" in decision.reason
    assert decision.signals.get("ema_open_confirm") == "put"


def test_breakthrough_next_open_confirms_calls():
    # Setup closed through from below; this bar did not close-cross again.
    decision = _eval(
        prev2_close=99.7,
        prev2_ema=100.0,
        prev_open=99.8,
        prev_high=100.6,
        prev_low=99.7,
        prev_close=100.4,
        open=100.5,
        close=100.7,
        high=100.9,
        low=100.3,
    )
    assert decision.action == "enter_call"
    assert "breakthrough" in decision.reason


def test_breakthrough_fails_when_next_open_is_back_through():
    decision = _eval(
        prev2_close=99.7,
        prev2_ema=100.0,
        prev_open=99.8,
        prev_high=100.6,
        prev_low=99.7,
        prev_close=100.4,
        open=99.9,
        close=100.1,
        high=100.3,
        low=99.8,
    )
    assert decision.action == "hold"


def test_bounce_needs_the_next_open_above():
    assert (
        next_open_ema_entry(
            setup_open=100.5,
            setup_high=100.7,
            setup_low=99.9,
            setup_close=100.4,
            setup_ema=100.0,
            confirm_open=99.95,
            prior_close=100.6,
            prior_ema=100.0,
        )
        is None
    )


def test_close_cross_still_buys_without_waiting():
    decision = _eval(
        prev2_close=99.5,
        prev_close=99.6,
        prev_open=99.5,
        prev_high=99.8,
        prev_low=99.4,
        close=100.4,
        open=99.7,
        high=100.5,
        low=99.6,
    )
    assert decision.action == "enter_call"
    assert "crossed above" in decision.reason
