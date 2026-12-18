from pathlib import Path

from options_bot.bot import OptionsBot
from options_bot.broker import ContractPick, OrderFill
from options_bot.config import BotConfig
from options_bot.state import load_state
from options_bot.strategy import Decision, OpenPosition


class _FillBroker:
    def __init__(self, exit_price: float):
        self.exit_price = exit_price
        self.buys = 0

    def option_mark(self, symbol: str) -> float:
        return self.exit_price

    def submit_sell(self, symbol: str, qty: int, dry_run: bool = False) -> OrderFill:
        return OrderFill("sell-1", symbol, qty, "sell", self.exit_price, "filled")

    def submit_buy(self, symbol: str, qty: int, dry_run: bool = False) -> OrderFill:
        self.buys += 1
        return OrderFill("buy-1", symbol, qty, "buy", 1.0, "filled")

    def open_option_positions(self):
        return []

    def pick_near_term_contract(self, option_type: str) -> ContractPick:
        return ContractPick("QQQput", option_type, 600.0, "2026-12-16", 620.0, "otm")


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


def test_size_resets_to_starting_on_a_new_session(tmp_path: Path):
    cfg = BotConfig(state_path=str(tmp_path / "state.json"), log_path=str(tmp_path / "bot.log"))
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.state.size = 8
    bot.state.size_session_date = "2026-12-11"
    bot.reset_size_if_new_session("2026-12-11")
    assert bot.state.size == 8
    bot.reset_size_if_new_session("2026-12-12")
    assert bot.state.size == 1
    bot.state.size = 4
    bot.reset_size_if_new_session("2026-12-12")
    assert bot.state.size == 4


def test_winning_exit_stops_the_rest_of_the_day(tmp_path: Path):
    cfg = BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        stop_after_profit=True,
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(3.0)
    bot.state.set_position(OpenPosition(option_type="call", qty=1, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=1, option_type="call"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.profit_stop_date == "2026-12-16"
    assert bot.state.open_position() is None
    bot.execute(
        Decision(action="enter_put", reason="next cross", qty=1, option_type="put"),
        bar_ts="2026-12-16 16:41:00+00:00",
    )
    assert bot.state.open_position() is None
    assert bot.broker.buys == 0


def test_a_small_win_does_not_stop_a_red_day(tmp_path: Path):
    cfg = BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        stop_after_profit=True,
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.0)
    bot.state.set_position(OpenPosition(option_type="call", qty=1, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=1, option_type="call"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.day_realized_pnl == -100.0
    assert bot.state.profit_stop_date is None
    bot.broker.exit_price = 1.2
    bot.state.set_position(OpenPosition(option_type="put", qty=1, entry_price=1.0, symbol="QQQput"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=1, option_type="put"),
        bar_ts="2026-12-16 16:41:00+00:00",
    )
    assert bot.state.day_realized_pnl == -80.0
    assert bot.state.profit_stop_date is None
    bot.broker.exit_price = 2.0
    bot.state.set_position(OpenPosition(option_type="call", qty=1, entry_price=1.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=1, option_type="call"),
        bar_ts="2026-12-16 16:42:00+00:00",
    )
    assert bot.state.day_realized_pnl == 20.0
    assert bot.state.profit_stop_date == "2026-12-16"


def test_winning_flip_still_opens_while_the_day_is_red(tmp_path: Path):
    cfg = BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        stop_after_profit=True,
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.5)
    bot.state.day_realized_pnl = -500.0
    bot.state.set_position(OpenPosition(option_type="call", qty=1, entry_price=1.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="flip_to_puts", reason="both crosses", qty=1, option_type="put"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.profit_stop_date is None
    assert bot.state.open_position() is not None
    assert bot.broker.buys == 1


def test_losing_exit_does_not_stop_the_day(tmp_path: Path):
    cfg = BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        stop_after_profit=True,
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.5)
    bot.state.set_position(OpenPosition(option_type="call", qty=1, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=1, option_type="call"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.profit_stop_date is None


def test_winning_flip_does_not_open_the_other_side(tmp_path: Path):
    cfg = BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        stop_after_profit=True,
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(3.0)
    bot.state.set_position(OpenPosition(option_type="call", qty=1, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="flip_to_puts", reason="both crosses", qty=1, option_type="put"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.open_position() is None
    assert bot.broker.buys == 0


def _max_size_cfg(tmp_path: Path, **overrides) -> BotConfig:
    settings = {"max_contracts": 17, **overrides}
    return BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        **settings,
    )


def test_losing_exit_at_max_size_ends_the_day(tmp_path: Path):
    bot = OptionsBot(_max_size_cfg(tmp_path), skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.5)
    bot.state.set_position(OpenPosition(option_type="call", qty=17, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=17, option_type="call"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.loss_stop_date == "2026-12-16"
    assert bot.state.profit_stop_date is None
    bot.execute(
        Decision(action="enter_put", reason="next cross", qty=17, option_type="put"),
        bar_ts="2026-12-16 16:41:00+00:00",
    )
    assert bot.state.open_position() is None
    assert bot.broker.buys == 0
    assert load_state(bot.cfg.state_path).loss_stop_date == "2026-12-16"


def test_losing_flip_at_max_size_does_not_open_the_other_side(tmp_path: Path):
    bot = OptionsBot(_max_size_cfg(tmp_path), skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.5)
    bot.state.set_position(OpenPosition(option_type="call", qty=17, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="flip_to_puts", reason="both crosses", qty=17, option_type="put"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.loss_stop_date == "2026-12-16"
    assert bot.state.open_position() is None
    assert bot.broker.buys == 0


def test_losing_flip_with_no_cap_opens_the_grown_other_side(tmp_path: Path):
    bot = OptionsBot(_max_size_cfg(tmp_path, max_contracts=0), skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.5)
    bot.state.size = 15
    bot.state.losses_today = 8
    bot.state.set_position(OpenPosition(option_type="call", qty=15, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="flip_to_puts", reason="both crosses", qty=19, option_type="put"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.loss_stop_date is None
    opened = bot.state.open_position()
    assert opened is not None
    assert opened.option_type == "put"
    assert opened.qty == 19
    assert bot.state.size == 19
    assert bot.broker.buys == 1


def test_losing_exit_below_max_size_keeps_trading(tmp_path: Path):
    bot = OptionsBot(_max_size_cfg(tmp_path), skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.5)
    bot.state.set_position(OpenPosition(option_type="call", qty=16, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=16, option_type="call"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.loss_stop_date is None


def test_winning_exit_at_max_size_does_not_book_a_loss_day(tmp_path: Path):
    bot = OptionsBot(_max_size_cfg(tmp_path), skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(2.1)
    bot.state.day_realized_pnl = -5000.0
    bot.state.set_position(OpenPosition(option_type="call", qty=17, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=17, option_type="call"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.loss_stop_date is None
    assert bot.state.profit_stop_date is None


def test_max_loss_stop_can_be_turned_off(tmp_path: Path):
    bot = OptionsBot(_max_size_cfg(tmp_path, stop_after_max_loss=False), skip_broker=True, dry_run=True)
    bot.broker = _FillBroker(1.5)
    bot.state.set_position(OpenPosition(option_type="call", qty=17, entry_price=2.0, symbol="QQQcall"))
    bot.execute(
        Decision(action="signal_exit", reason="5 ema", qty=17, option_type="call"),
        bar_ts="2026-12-16 16:40:00+00:00",
    )
    assert bot.state.loss_stop_date is None


def test_next_session_clears_the_max_loss_stop(tmp_path: Path):
    bot = OptionsBot(_max_size_cfg(tmp_path), skip_broker=True, dry_run=True)
    bot.state.size_session_date = "2026-12-16"
    bot.state.loss_stop_date = "2026-12-16"
    bot.reset_size_if_new_session("2026-12-17")
    assert bot.state.loss_stop_date is None


def test_pnl_reset_clears_the_day_stop_and_size(tmp_path: Path):
    cfg = BotConfig(
        state_path=str(tmp_path / "state.json"),
        log_path=str(tmp_path / "bot.log"),
        pnl_reset_at="2026-12-16T18:51:46+00:00",
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.state.size = 16
    bot.state.profit_stop_date = "2026-12-16"
    bot.state.day_stop_checked = "2026-12-16"
    bot.apply_pnl_reset()
    assert bot.state.size == 1
    assert bot.state.profit_stop_date is None
    assert bot.state.day_stop_checked is None
    bot.state.size = 8
    bot.apply_pnl_reset()
    assert bot.state.size == 8


def test_next_session_clears_the_day_stop(tmp_path: Path):
    cfg = BotConfig(state_path=str(tmp_path / "state.json"), log_path=str(tmp_path / "bot.log"))
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.state.size_session_date = "2026-12-16"
    bot.state.profit_stop_date = "2026-12-16"
    bot.state.day_stop_checked = "2026-12-16"
    bot.reset_size_if_new_session("2026-12-17")
    assert bot.state.profit_stop_date is None
    assert bot.state.day_stop_checked is None


def test_resume_clears_halt(tmp_path: Path):
    cfg = BotConfig(state_path=str(tmp_path / "state.json"), log_path=str(tmp_path / "bot.log"))
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    bot.state.profits_secured = True
    bot.resume()
    assert bot.state.profits_secured is False
    assert load_state(cfg.state_path).profits_secured is False
