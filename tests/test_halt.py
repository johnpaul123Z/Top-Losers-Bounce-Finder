from pathlib import Path

from options_bot.bot import OptionsBot
from options_bot.config import BotConfig
from options_bot.state import load_state
from options_bot.strategy import Decision, OpenPosition


def test_execute_take_profit_halts_and_persists(tmp_path: Path):
    cfg = BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        halt_after_take_profit=True,
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.state.set_position(OpenPosition(option_type="call", qty=1, entry_price=2.0, symbol="SIMCALL"))
    bot.execute(Decision(action="take_profit", reason="tp $100", qty=1, option_type="call"))
    assert bot.state.profits_secured is True
    assert bot.state.open_position() is None
    saved = load_state(cfg.state_path)
    assert saved.profits_secured is True


def test_size_resets_to_start_on_a_new_session(tmp_path: Path):
    cfg = BotConfig(state_path=str(tmp_path / "state.json"), log_path=str(tmp_path / "bot.log"))
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.state.size = 12
    bot.state.size_session_date = "2026-12-11"
    bot.reset_size_if_new_session("2026-12-11")
    assert bot.state.size == 12
    bot.reset_size_if_new_session("2026-12-12")
    assert bot.state.size == cfg.starting_contracts
    bot.state.size = 9
    bot.reset_size_if_new_session("2026-12-12")
    assert bot.state.size == 9


def test_resume_clears_halt(tmp_path: Path):
    cfg = BotConfig(state_path=str(tmp_path / "state.json"), log_path=str(tmp_path / "bot.log"))
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.state.profits_secured = True
    bot.resume()
    assert bot.state.profits_secured is False
    assert load_state(cfg.state_path).profits_secured is False
