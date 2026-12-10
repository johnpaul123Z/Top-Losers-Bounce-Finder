from options_bot.config import load_config


def test_yaml_defaults_include_otm_puts():
    cfg = load_config()
    assert cfg.underlying == "QQQ"
    assert cfg.ema_length == 200
    assert cfg.supertrend_atr_period == 10
    assert cfg.supertrend_multiplier == 3.0
    assert cfg.take_profit_dollars == 100.0
    assert cfg.halt_after_take_profit is True
    assert cfg.starting_contracts == 1
    assert cfg.max_contracts == 8
    assert cfg.call_strike_mode == "atm"
    assert cfg.put_strike_mode == "otm"
    assert cfg.otm_steps == 1
