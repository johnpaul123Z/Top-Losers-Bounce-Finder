from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from options_bot.strategy import OpenPosition


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class BotState:
    size: int = 1
    losses_today: int = 0
    day_realized_pnl: float = 0.0
    last_bar_ts: Optional[str] = None
    position: Optional[dict[str, Any]] = None
    last_trade: Optional[dict[str, Any]] = None
    profits_secured: bool = False
    halted_at: Optional[str] = None
    session_trade_date: Optional[str] = None
    size_session_date: Optional[str] = None
    premarket_high: Optional[float] = None
    premarket_low: Optional[float] = None
    applied_pnl_reset_at: Optional[str] = None
    profit_stop_date: Optional[str] = None
    loss_stop_date: Optional[str] = None
    day_stop_checked: Optional[str] = None
    updated_at: Optional[str] = None

    def open_position(self) -> Optional[OpenPosition]:
        if not self.position:
            return None
        return OpenPosition(
            option_type=str(self.position.get("option_type") or ""),
            qty=int(self.position.get("qty") or 0),
            entry_price=float(self.position.get("entry_price") or 0.0),
            symbol=str(self.position.get("symbol") or ""),
        )

    def set_position(self, pos: Optional[OpenPosition], extra: Optional[dict[str, Any]] = None) -> None:
        if pos is None:
            self.position = None
        else:
            payload = {
                "option_type": pos.option_type,
                "qty": pos.qty,
                "entry_price": pos.entry_price,
                "symbol": pos.symbol,
            }
            if extra:
                payload.update(extra)
            self.position = payload
        self.updated_at = _now_iso()


def load_state(path: str | Path, starting_size: int = 1) -> BotState:
    state_path = Path(path)
    if not state_path.exists():
        return BotState(size=starting_size, updated_at=_now_iso())
    raw = json.loads(state_path.read_text(encoding="utf-8"))
    return BotState(
        size=int(raw.get("size") or starting_size),
        losses_today=int(raw.get("losses_today") or 0),
        day_realized_pnl=float(raw.get("day_realized_pnl") or 0.0),
        last_bar_ts=raw.get("last_bar_ts"),
        position=raw.get("position"),
        last_trade=raw.get("last_trade"),
        profits_secured=bool(raw.get("profits_secured")),
        halted_at=raw.get("halted_at"),
        session_trade_date=raw.get("session_trade_date"),
        size_session_date=raw.get("size_session_date"),
        premarket_high=raw.get("premarket_high"),
        premarket_low=raw.get("premarket_low"),
        applied_pnl_reset_at=raw.get("applied_pnl_reset_at"),
        profit_stop_date=raw.get("profit_stop_date"),
        loss_stop_date=raw.get("loss_stop_date"),
        day_stop_checked=raw.get("day_stop_checked"),
        updated_at=raw.get("updated_at"),
    )


def save_state(path: str | Path, state: BotState) -> None:
    state_path = Path(path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state.updated_at = _now_iso()
    state_path.write_text(json.dumps(asdict(state), indent=2, default=str) + "\n", encoding="utf-8")
