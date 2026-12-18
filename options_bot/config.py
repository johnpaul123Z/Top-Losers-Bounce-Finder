from __future__ import annotations

import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).with_name("config.yaml")


@dataclass
class BotConfig:
    underlying: str = "QQQ"
    ema_length: int = 200
    ema_exit_length: int = 5
    supertrend_atr_period: int = 10
    supertrend_multiplier: float = 1.0
    take_profit_dollars: float = 100.0
    use_take_profit: bool = False
    halt_after_take_profit: bool = False
    # Any winning close stops new entries until the next regular session.
    stop_after_profit: bool = True
    # A losing exit at max_contracts ends the day. The session is booked as a loss.
    # Ignored when max_contracts is 0 (no cap).
    stop_after_max_loss: bool = True
    starting_contracts: int = 1
    # Losing streak grows by 1.25x, rounded up: 1, 2, 3, 4, 5, 7, 9, ... 0 means no cap.
    max_contracts: int = 0
    # New EMA-cross entries allowed all regular session. Losing opposite crosses reverse.
    first_cross_only: bool = False
    # 09:30–16:00 ET is 8:30 CT open through the RTH close (3:00 CT).
    entry_window_end_et: str = "16:00"
    premarket_start_et: str = "04:00"
    use_premarket_levels: bool = False
    require_supertrend_agree_on_entry: bool = False
    option_multiplier: int = 100
    poll_seconds: float = 5.0
    max_dte: int = 10
    zero_dte_cutoff_et: str = "15:00"
    session_start_et: str = "09:30"
    session_end_et: str = "16:00"
    # Sell any open option at session_flatten_et. Options are not held overnight.
    use_session_flatten: bool = True
    session_flatten_et: str = "15:59"
    bar_lookback_minutes: int = 500
    # Every buy is 2 strikes out of the money (calls above spot, puts below).
    call_strike_mode: str = "otm"
    put_strike_mode: str = "otm"
    otm_steps: int = 2
    state_path: str = "data/options_bot_state.json"
    log_path: str = "data/options_bot.log"
    # Fills before this UTC timestamp are left off the desk. Empty counts everything.
    pnl_reset_at: str = ""

    def clamp_qty(self, qty: int) -> int:
        qty = max(self.starting_contracts, int(qty))
        if self.max_contracts > 0:
            qty = min(qty, self.max_contracts)
        return qty


def _coerce(field_type: Any, value: Any) -> Any:
    if value is None:
        return value
    origin = getattr(field_type, "__origin__", None)
    if origin is not None:
        return value
    if field_type is bool:
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
    if field_type is int:
        return int(value)
    if field_type is float:
        return float(value)
    if field_type is str:
        return str(value)
    return value


def _apply_env_paths(cfg: BotConfig) -> None:
    state_path = os.getenv("OPTIONS_BOT_STATE_PATH", "").strip()
    log_path = os.getenv("OPTIONS_BOT_LOG_PATH", "").strip()
    if state_path:
        cfg.state_path = state_path
    if log_path:
        cfg.log_path = log_path


def load_config(path: str | Path | None = None) -> BotConfig:
    cfg = BotConfig()
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        _apply_env_paths(cfg)
        return cfg
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Config file must be a mapping: {config_path}")
    allowed = {f.name: f.type for f in fields(BotConfig)}
    updates: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in allowed:
            continue
        updates[key] = _coerce(allowed[key], value)
    for key, value in updates.items():
        setattr(cfg, key, value)
    if cfg.max_contracts < 0:
        raise ValueError("max_contracts must be 0 (no cap) or >= starting_contracts")
    if cfg.max_contracts > 0 and cfg.max_contracts < cfg.starting_contracts:
        raise ValueError("max_contracts must be >= starting_contracts")
    if cfg.starting_contracts < 1:
        raise ValueError("starting_contracts must be >= 1")
    cfg.call_strike_mode = str(cfg.call_strike_mode or "atm").lower()
    cfg.put_strike_mode = str(cfg.put_strike_mode or "otm").lower()
    for mode_name, mode in (("call_strike_mode", cfg.call_strike_mode), ("put_strike_mode", cfg.put_strike_mode)):
        if mode not in {"atm", "otm"}:
            raise ValueError(f"{mode_name} must be 'atm' or 'otm'")
    cfg.otm_steps = max(1, int(cfg.otm_steps))
    _apply_env_paths(cfg)
    return cfg


def config_dict(cfg: BotConfig) -> dict[str, Any]:
    return asdict(cfg)
