from options_bot.bot import simulate_once
from options_bot.config import BotConfig


def test_simulate_emits_call_entry_on_ema_cross():
    decision = simulate_once(BotConfig())
    assert decision.action == "enter_call"
    assert decision.qty == 1
    assert decision.signals.get("ema_cross") == "above"
