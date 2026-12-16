from api import should_run_options_bot_in_api
from options_bot.config import load_config


def test_options_bot_stays_off_locally(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("OPTIONS_BOT_IN_API", raising=False)
    assert should_run_options_bot_in_api() is False


def test_options_bot_starts_on_render(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPTIONS_BOT_IN_API", raising=False)
    assert should_run_options_bot_in_api() is True


def test_options_bot_can_be_forced_off_on_render(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("OPTIONS_BOT_IN_API", "false")
    assert should_run_options_bot_in_api() is False


def test_env_paths_override_yaml(monkeypatch, tmp_path):
    state = tmp_path / "state.json"
    log = tmp_path / "bot.log"
    monkeypatch.setenv("OPTIONS_BOT_STATE_PATH", str(state))
    monkeypatch.setenv("OPTIONS_BOT_LOG_PATH", str(log))
    cfg = load_config()
    assert cfg.state_path == str(state)
    assert cfg.log_path == str(log)


def test_yaml_defaults_include_otm_puts():
    cfg = load_config()
    assert cfg.underlying == "QQQ"
    assert cfg.ema_length == 200
    assert cfg.ema_exit_length == 5
    assert cfg.supertrend_atr_period == 10
    assert cfg.supertrend_multiplier == 1.0
    assert cfg.take_profit_dollars == 100.0
    assert cfg.use_take_profit is False
    assert cfg.halt_after_take_profit is False
    assert cfg.stop_after_profit is True
    assert cfg.stop_after_max_loss is True
    assert cfg.starting_contracts == 1
    assert cfg.max_contracts == 17
    assert cfg.use_session_flatten is True
    assert cfg.first_cross_only is False
    assert cfg.entry_window_end_et == "16:00"
    assert cfg.use_premarket_levels is False
    assert cfg.require_supertrend_agree_on_entry is False
    assert cfg.call_strike_mode == "otm"
    assert cfg.put_strike_mode == "otm"
    assert cfg.otm_steps == 2
