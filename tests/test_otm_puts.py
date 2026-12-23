from options_bot.config import BotConfig
from options_bot.contracts import nearest_atm, otm_call_strike, otm_put_strike, pick_strike
from options_bot.strategy import OpenPosition, evaluate


STRIKES = [98.0, 99.0, 100.0, 101.0, 102.0]


def test_atm_vs_first_otm():
    spot = 100.0
    assert nearest_atm(STRIKES, spot) == 100.0
    assert otm_call_strike(STRIKES, spot, steps=1) == 101.0
    assert otm_put_strike(STRIKES, spot, steps=1) == 99.0
    assert otm_call_strike(STRIKES, spot, steps=2) == 102.0
    assert otm_put_strike(STRIKES, spot, steps=2) == 98.0


def test_pick_strike_modes():
    spot = 100.4
    assert pick_strike(STRIKES, spot, "call", mode="atm") == 100.0
    assert pick_strike(STRIKES, spot, "call", mode="otm") == 101.0
    assert pick_strike(STRIKES, spot, "put", mode="otm") == 100.0
    assert pick_strike(STRIKES, 100.0, "put", mode="otm") == 99.0
    assert pick_strike(STRIKES, 100.0, "call", mode="otm", otm_steps=2) == 102.0
    assert pick_strike(STRIKES, 100.0, "put", mode="otm", otm_steps=2) == 98.0


def test_losing_call_flips_to_two_otm_puts():
    cfg = BotConfig(starting_contracts=1)
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00, symbol="QQQcall")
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
        size=1,
        cfg=cfg,
        prev_ema_fast=100.4,
        ema_fast=99.2,
    )
    assert decision.action == "flip_to_puts"
    assert decision.option_type == "put"
    assert decision.qty == 2
    assert "OTM" in decision.reason


def test_losing_flip_grows_past_the_old_17_cap():
    cfg = BotConfig(starting_contracts=1, max_contracts=0)
    pos = OpenPosition(option_type="call", qty=15, entry_price=2.00, symbol="QQQcall")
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
        size=15,
        cfg=cfg,
        prev_ema_fast=100.4,
        ema_fast=99.2,
        losses_today=8,
    )
    assert decision.action == "flip_to_puts"
    assert decision.qty == 19


def test_200_cross_alone_sells_an_open_call_and_buys_puts():
    pos = OpenPosition(option_type="call", qty=1, entry_price=2.00)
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
        size=1,
        cfg=BotConfig(),
    )
    assert decision.action == "flip_to_puts"
    assert decision.qty == 2


def test_200_cross_alone_sells_an_open_put_and_buys_calls():
    pos = OpenPosition(option_type="put", qty=1, entry_price=2.00)
    decision = evaluate(
        prev_close=99.0,
        close=101.0,
        prev_ema=100.0,
        ema=100.0,
        prev_ema_fast=100.4,
        ema_fast=100.6,
        low=98.8,
        high=101.2,
        st_direction=1.0,
        prev_st_direction=1.0,
        st_lower=95.0,
        st_upper=110.0,
        position=pos,
        mark=1.40,
        size=1,
        cfg=BotConfig(),
    )
    assert decision.action == "flip_to_calls"
    assert decision.qty == 2


def test_default_config_is_two_strike_otm():
    cfg = BotConfig()
    assert cfg.call_strike_mode == "otm"
    assert cfg.put_strike_mode == "otm"
    assert cfg.otm_steps == 2
