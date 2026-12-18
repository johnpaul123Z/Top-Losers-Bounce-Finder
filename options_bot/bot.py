from __future__ import annotations

import argparse
import logging
import tempfile
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from options_bot.broker import (
    AlpacaPaperBroker,
    OptionsApiGap,
    PaperOnlyError,
    in_regular_hours,
    ET,
)
from options_bot.config import BotConfig, load_config
from options_bot.indicators import add_indicators
from options_bot.levels import in_entry_window, is_session_flatten, premarket_high_low
from options_bot.logging_utils import log_event, setup_logging
from options_bot.signals import had_prior_session_ema_cross
from options_bot.sizing import size_after_pnl
from options_bot.state import BotState, load_state, save_state
from options_bot.strategy import Decision, OpenPosition, evaluate, position_pnl

logger = logging.getLogger("options_bot")


class OptionsBot:
    def __init__(
        self,
        cfg: BotConfig,
        *,
        broker: Optional[AlpacaPaperBroker] = None,
        dry_run: bool = False,
        skip_broker: bool = False,
    ):
        self.cfg = cfg
        self.dry_run = dry_run
        self.broker = None if skip_broker else broker
        self.state = load_state(cfg.state_path, starting_size=cfg.starting_contracts)
        self.state.size = cfg.clamp_qty(self.state.size)

    def apply_pnl_reset(self) -> None:
        """One-time flatten and size reset when the desk scoreboard starts over."""
        stamp = str(getattr(self.cfg, "pnl_reset_at", "") or "").strip()
        if not stamp or self.state.applied_pnl_reset_at == stamp:
            return
        if self.broker is not None and not self.dry_run:
            try:
                self.broker.close_all_options()
            except Exception as exc:  # noqa: BLE001 — still clear the local book
                log_event(logger, "pnl_reset_flatten_failed", error=str(exc))
        self.state.set_position(None)
        self.state.size = self.cfg.starting_contracts
        self.state.losses_today = 0
        self.state.day_realized_pnl = 0.0
        self.state.profits_secured = False
        self.state.halted_at = None
        self.state.last_trade = None
        self.state.profit_stop_date = None
        self.state.loss_stop_date = None
        self.state.day_stop_checked = None
        self.state.applied_pnl_reset_at = stamp
        log_event(logger, "pnl_reset", at=stamp, size=self.state.size)
        self.persist()

    def attach_broker(self) -> AlpacaPaperBroker:
        if self.broker is None:
            self.broker = AlpacaPaperBroker(self.cfg)
        return self.broker

    def persist(self) -> None:
        save_state(self.cfg.state_path, self.state)

    def reset_size_if_new_session(self, session_date: Optional[str]) -> None:
        """Size starts at starting_contracts each ET regular session."""
        if not session_date or self.state.size_session_date == session_date:
            return
        old = self.state.size
        self.state.size = self.cfg.starting_contracts
        self.state.losses_today = 0
        self.state.day_realized_pnl = 0.0
        self.state.size_session_date = session_date
        self.state.profit_stop_date = None
        self.state.loss_stop_date = None
        self.state.day_stop_checked = None
        if old != self.state.size:
            log_event(
                logger,
                "size_reset",
                old=old,
                new=self.state.size,
                session_date=session_date,
                reason=f"new trading day; size back to {self.cfg.starting_contracts}",
            )

    def process_bars(
        self, bars: pd.DataFrame, *, mark: Optional[float] = None, raw_bars: Optional[pd.DataFrame] = None
    ) -> Decision:
        if bars is None or bars.empty or len(bars) < max(self.cfg.ema_length + 2, 15):
            decision = Decision(action="hold", reason="not enough 1-minute bars for 200 EMA / Supertrend")
            log_event(logger, "signal", **_decision_fields(decision), size=self.state.size)
            return decision

        frame = add_indicators(
            bars,
            ema_length=self.cfg.ema_length,
            ema_exit_length=self.cfg.ema_exit_length,
            atr_period=self.cfg.supertrend_atr_period,
            multiplier=self.cfg.supertrend_multiplier,
        )
        last = frame.iloc[-1]
        prev = frame.iloc[-2]
        prev2 = frame.iloc[-3] if len(frame) >= 3 else None
        bar_ts = str(frame.index[-1])
        just_entered = self.state.last_bar_ts == bar_ts and bool((self.state.last_trade or {}).get("entered_this_bar"))
        position = self.state.open_position()
        if position and mark is None and self.broker and position.symbol:
            mark = self.broker.option_mark(position.symbol)

        session_date = _session_date(frame.index[-1])
        self.reset_size_if_new_session(session_date)
        self._catch_up_day_stop(session_date)
        already_used_session = bool(
            self.cfg.first_cross_only
            and (
                had_prior_session_ema_cross(
                    frame,
                    session_start_et=self.cfg.session_start_et,
                    require_supertrend_agree=self.cfg.require_supertrend_agree_on_entry,
                )
                or self.state.session_trade_date == session_date
            )
        )
        window = in_entry_window(
            frame.index[-1],
            self.cfg.session_start_et,
            self.cfg.entry_window_end_et,
        )
        flatten = False
        if self.cfg.use_session_flatten:
            flatten = is_session_flatten(frame.index[-1], self.cfg.session_flatten_et)
            if position is not None and self.state.last_bar_ts:
                prior_session = _session_date(self.state.last_bar_ts)
                if prior_session and session_date and prior_session != session_date:
                    flatten = True
        pmh = pml = None
        if self.cfg.use_premarket_levels and session_date:
            from datetime import date as _date

            day = _date.fromisoformat(session_date)
            pmh, pml = premarket_high_low(
                raw_bars if raw_bars is not None else bars,
                day,
                premarket_start_et=self.cfg.premarket_start_et,
                session_start_et=self.cfg.session_start_et,
            )
            self.state.premarket_high = pmh
            self.state.premarket_low = pml

        decision = evaluate(
            prev_close=float(prev["close"]),
            close=float(last["close"]),
            prev_ema=float(prev["ema"]),
            ema=float(last["ema"]),
            prev_ema_fast=_opt_float(prev.get("ema_fast")),
            ema_fast=_opt_float(last.get("ema_fast")),
            low=float(last["low"]),
            high=float(last["high"]),
            open=_opt_float(last.get("open")),
            prev_open=_opt_float(prev.get("open")),
            prev_high=_opt_float(prev.get("high")),
            prev_low=_opt_float(prev.get("low")),
            prev2_close=_opt_float(prev2.get("close")) if prev2 is not None else None,
            prev2_ema=_opt_float(prev2.get("ema")) if prev2 is not None else None,
            st_direction=_opt_float(last.get("direction")),
            prev_st_direction=_opt_float(prev.get("direction")),
            st_lower=_opt_float(last.get("lower")),
            st_upper=_opt_float(last.get("upper")),
            position=position,
            mark=mark,
            size=self.state.size,
            cfg=self.cfg,
            allow_exits=not just_entered,
            profits_secured=bool(self.state.profits_secured and self.cfg.halt_after_take_profit),
            allow_new_entry=not already_used_session,
            done_for_day=self._stopped_today(session_date),
            in_entry_window=window,
            session_flatten=flatten,
            premarket_high=pmh,
            premarket_low=pml,
            losses_today=self.state.losses_today,
        )
        log_event(
            logger,
            "signal",
            bar_ts=bar_ts,
            **_decision_fields(decision),
            size=self.state.size,
        )
        return decision

    def execute(self, decision: Decision, *, bar_ts: Optional[str] = None) -> None:
        if decision.action == "hold":
            if bar_ts:
                self.state.last_bar_ts = bar_ts
                self.persist()
            return

        if decision.action == "enter_call":
            self._open("call", decision.qty, reason=decision.reason, bar_ts=bar_ts)
            return
        if decision.action == "enter_put":
            self._open("put", decision.qty, reason=decision.reason, bar_ts=bar_ts)
            return
        if decision.action == "take_profit":
            pnl = self._close(reason=decision.reason)
            self._apply_pnl(pnl, hit_take_profit=True)
            self._secure_profits(pnl, reason=decision.reason)
            self._remember_profit(pnl, bar_ts)
            if bar_ts:
                self.state.last_bar_ts = bar_ts
            self.persist()
            return
        if decision.action in {"supertrend_exit", "signal_exit", "level_exit", "session_exit"}:
            pnl = self._close(reason=decision.reason)
            self._apply_pnl(pnl, hit_take_profit=False)
            if (
                self.cfg.use_take_profit
                and pnl is not None
                and pnl >= self.cfg.take_profit_dollars
            ):
                self._secure_profits(pnl, reason=decision.reason)
            self._remember_profit(pnl, bar_ts)
            self._remember_max_loss(pnl, bar_ts)
            if bar_ts:
                self.state.last_bar_ts = bar_ts
            self.persist()
            return
        if decision.action == "flip_to_puts":
            pnl = self._close(reason=decision.reason)
            self._apply_pnl(pnl, hit_take_profit=False)
            self._remember_profit(pnl, bar_ts)
            self._remember_max_loss(pnl, bar_ts)
            if self._stopped_today(bar_ts):
                self._skip_day("put", bar_ts)
                return
            self._open("put", decision.qty, reason=decision.reason, bar_ts=bar_ts)
            return
        if decision.action == "flip_to_calls":
            pnl = self._close(reason=decision.reason)
            self._apply_pnl(pnl, hit_take_profit=False)
            self._remember_profit(pnl, bar_ts)
            self._remember_max_loss(pnl, bar_ts)
            if self._stopped_today(bar_ts):
                self._skip_day("call", bar_ts)
                return
            self._open("call", decision.qty, reason=decision.reason, bar_ts=bar_ts)
            return

    def _apply_pnl(self, pnl: Optional[float], *, hit_take_profit: bool) -> None:
        old = self.state.size
        if pnl is None:
            if hit_take_profit:
                self.state.losses_today = 0
                self.state.size = self.cfg.starting_contracts
            log_event(
                logger,
                "size_step",
                old=old,
                new=self.state.size,
                reason="pnl unknown; size reset on take-profit" if hit_take_profit else "pnl unknown; size unchanged",
            )
            return
        forced_tp = bool(self.cfg.use_take_profit) and (
            hit_take_profit or pnl >= self.cfg.take_profit_dollars
        )
        booked = self.state.losses_today
        if pnl < 0 and not forced_tp:
            self.state.losses_today = booked + 1
        new = size_after_pnl(
            old,
            pnl,
            take_profit_dollars=self.cfg.take_profit_dollars,
            starting_contracts=self.cfg.starting_contracts,
            max_contracts=self.cfg.max_contracts,
            losses_today=booked,
        )
        if forced_tp or pnl > 0:
            self.state.losses_today = 0
            new = self.cfg.starting_contracts
        self.state.size = self.cfg.clamp_qty(new)
        log_event(
            logger,
            "size_step",
            old=old,
            new=self.state.size,
            pnl=pnl,
            hit_take_profit=forced_tp,
            last_was_loss=pnl < 0,
        )

    def _secure_profits(self, pnl: Optional[float], *, reason: str) -> None:
        if not self.cfg.halt_after_take_profit:
            return
        self.state.profits_secured = True
        self.state.halted_at = datetime.now(timezone.utc).isoformat()
        log_event(
            logger,
            "halt",
            reason="profits secured; stopped trading",
            pnl=pnl,
            exit_reason=reason,
        )

    def resume(self) -> None:
        self.state.profits_secured = False
        self.state.halted_at = None
        self.state.size = self.cfg.starting_contracts
        self.state.losses_today = 0
        log_event(logger, "resume", reason="halt cleared; entries allowed again")
        self.persist()

    def _stopped_today(self, when: Optional[str] = None) -> bool:
        if when and len(str(when)) > 10:
            session = _session_date(when)
        else:
            session = when or datetime.now(ET).date().isoformat()
        if not session:
            return False
        if self.cfg.stop_after_profit and self.state.profit_stop_date == session:
            return True
        return bool(self.cfg.stop_after_max_loss and self.state.loss_stop_date == session)

    def _remember_max_loss(self, pnl: Optional[float], bar_ts: Optional[str]) -> None:
        """A losing exit at the largest size ends the day as a loss."""
        if not self.cfg.stop_after_max_loss or pnl is None or pnl >= 0:
            return
        cap = int(self.cfg.max_contracts)
        qty = int((self.state.last_trade or {}).get("qty") or 0)
        if cap <= 0 or qty < cap:
            return
        session = _session_date(bar_ts) if bar_ts else datetime.now(ET).date().isoformat()
        if not session:
            return
        self.state.loss_stop_date = session
        log_event(
            logger,
            "day_stop",
            pnl=pnl,
            qty=qty,
            day_pnl=self.state.day_realized_pnl,
            session_date=session,
            reason=f"lost at {qty} contracts; day booked as a loss, done for the day",
        )

    def _remember_profit(self, pnl: Optional[float], bar_ts: Optional[str]) -> None:
        if not self.cfg.stop_after_profit or pnl is None:
            return
        session = _session_date(bar_ts) if bar_ts else datetime.now(ET).date().isoformat()
        if not session:
            return
        self.state.day_realized_pnl = round(self.state.day_realized_pnl + float(pnl), 2)
        if self.state.day_realized_pnl <= 0:
            return
        self.state.profit_stop_date = session
        log_event(
            logger,
            "day_stop",
            pnl=pnl,
            day_pnl=self.state.day_realized_pnl,
            session_date=session,
            reason="daily pnl is positive; done for the day",
        )

    def _skip_day(self, option_type: str, bar_ts: Optional[str]) -> None:
        log_event(logger, "skip_entry", reason="done for the day (green, or lost at max size)", option_type=option_type)
        if bar_ts:
            self.state.last_bar_ts = bar_ts
        self.persist()

    def _catch_up_day_stop(self, session_date: Optional[str]) -> None:
        """Stop today when the session's realized P/L is already positive."""
        if not self.cfg.stop_after_profit or not session_date:
            return
        if self.state.profit_stop_date == session_date or self.state.day_stop_checked == session_date:
            return
        if self.broker is None or self.dry_run:
            return
        try:
            day_pnl = self._session_realized_pnl(session_date)
        except Exception as exc:  # noqa: BLE001 — try again next bar
            log_event(logger, "day_stop_check_failed", error=str(exc))
            return
        self.state.day_stop_checked = session_date
        self.state.day_realized_pnl = day_pnl
        if day_pnl > 0:
            self.state.profit_stop_date = session_date
            log_event(
                logger,
                "day_stop",
                day_pnl=day_pnl,
                session_date=session_date,
                reason="daily pnl is positive; done for the day",
            )
        self.persist()

    def _session_realized_pnl(self, session_date: str) -> float:
        from alpaca.trading.requests import GetOrdersRequest

        from options_bot.contracts import is_option_symbol
        from options_bot.dashboard import _norm, options_realized_pnl, orders_after_reset

        orders = list(self.broker.trading.get_orders(filter=GetOrdersRequest(status="all", limit=200)) or [])
        filled = [
            order
            for order in orders
            if is_option_symbol(str(getattr(order, "symbol", "") or ""))
            and _norm(getattr(order, "status", "")) in {"filled", "partially_filled"}
            and float(getattr(order, "filled_qty", 0) or 0) > 0
        ]
        filled = orders_after_reset(filled, self.cfg.pnl_reset_at)
        realized = options_realized_pnl(filled, multiplier=self.cfg.option_multiplier)
        for row in realized["dailyPnl"]:
            if row["date"] == session_date:
                return float(row["realizedPnl"])
        return 0.0

    def _open(self, option_type: str, qty: int, *, reason: str, bar_ts: Optional[str]) -> None:
        qty = self.cfg.clamp_qty(qty)
        if self._stopped_today(bar_ts):
            self._skip_day(option_type, bar_ts)
            return
        if self.state.profits_secured and self.cfg.halt_after_take_profit:
            log_event(logger, "skip_entry", reason="profits secured; stopped trading", option_type=option_type)
            return
        if self.state.open_position() is not None:
            log_event(logger, "skip_entry", reason="already have one open options position", option_type=option_type)
            return
        if self.broker is None and not self.dry_run:
            raise RuntimeError("No broker attached")

        pick = None
        fill = None
        if self.broker is not None:
            existing = self.broker.open_option_positions() if not self.dry_run else []
            if existing:
                log_event(
                    logger,
                    "skip_entry",
                    reason="broker already has an options position; one-at-a-time rule",
                    symbols=[str(p.symbol) for p in existing],
                )
                return
            pick = self.broker.pick_near_term_contract(option_type)
            log_event(
                logger,
                "contract",
                symbol=pick.symbol,
                option_type=pick.option_type,
                strike=pick.strike,
                expiration=pick.expiration,
                underlying_price=pick.underlying_price,
                strike_mode=pick.strike_mode,
                qty=qty,
            )
            fill = self.broker.submit_buy(pick.symbol, qty, dry_run=self.dry_run)
            log_event(
                logger,
                "fill",
                order_id=fill.order_id,
                symbol=fill.symbol,
                side=fill.side,
                qty=fill.qty,
                price=fill.filled_avg_price,
                status=fill.status,
                reason=reason,
            )
            entry = float(fill.filled_avg_price or 0.0)
            symbol = fill.symbol
        else:
            symbol = f"SIM{option_type.upper()}"
            entry = 1.0
            log_event(logger, "fill", order_id="simulate", symbol=symbol, side="buy", qty=qty, price=entry, reason=reason)

        self.state.set_position(
            OpenPosition(option_type=option_type, qty=qty, entry_price=entry, symbol=symbol),
            extra={"reason": reason, "strike": getattr(pick, "strike", None), "strike_mode": getattr(pick, "strike_mode", None)},
        )
        self.state.size = qty
        self.state.last_trade = {"side": "buy", "symbol": symbol, "qty": qty, "entered_this_bar": True}
        if bar_ts:
            self.state.session_trade_date = _session_date(bar_ts)
        elif self.cfg.first_cross_only:
            self.state.session_trade_date = datetime.now(ET).date().isoformat()
        if bar_ts:
            self.state.last_bar_ts = bar_ts
        self.persist()

    def _close(self, *, reason: str) -> Optional[float]:
        pos = self.state.open_position()
        if pos is None:
            log_event(logger, "skip_exit", reason="no local position to close")
            return None
        exit_price: Optional[float] = None
        if self.broker is not None and pos.symbol:
            mark = self.broker.option_mark(pos.symbol)
            fill = self.broker.submit_sell(pos.symbol, pos.qty, dry_run=self.dry_run)
            log_event(
                logger,
                "fill",
                order_id=fill.order_id,
                symbol=fill.symbol,
                side=fill.side,
                qty=fill.qty,
                price=fill.filled_avg_price,
                status=fill.status,
                reason=reason,
            )
            exit_price = fill.filled_avg_price if fill.filled_avg_price is not None else mark
        elif pos.symbol:
            log_event(logger, "fill", order_id="simulate", symbol=pos.symbol, side="sell", qty=pos.qty, reason=reason)

        pnl = None
        if exit_price is not None and pos.entry_price:
            pnl = position_pnl(pos, exit_price, self.cfg.option_multiplier)
        log_event(
            logger,
            "pnl",
            symbol=pos.symbol,
            option_type=pos.option_type,
            qty=pos.qty,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            pnl=pnl,
            reason=reason,
        )
        self.state.last_trade = {"side": "sell", "symbol": pos.symbol, "qty": pos.qty, "pnl": pnl, "reason": reason}
        self.state.set_position(None)
        self.persist()
        return pnl

    def step_once(self) -> Decision:
        broker = self.attach_broker()
        self.apply_pnl_reset()
        if not broker.is_market_open() and not self.dry_run:
            clock = broker.clock()
            decision = Decision(action="hold", reason="regular session closed; no trading")
            log_event(
                logger,
                "session",
                market_open=bool(getattr(clock, "is_open", False)),
                regular_hours=in_regular_hours(cfg=self.cfg),
                next_open=str(getattr(clock, "next_open", "")),
            )
            log_event(logger, "signal", **_decision_fields(decision), size=self.state.size)
            return decision
        raw = broker.fetch_minute_bars()
        # Premarket, after-hours, and overnight stay in the series so the 200 EMA
        # and Supertrend match a chart that includes them. Entries still wait
        # for regular hours; step_once does not run outside that session.
        bars = raw
        if bars is None or bars.empty:
            decision = Decision(action="hold", reason="no 1-minute bars")
            log_event(logger, "signal", **_decision_fields(decision))
            return decision
        last_ts = str(bars.index[-1])
        if self.state.last_bar_ts == last_ts:
            decision = Decision(action="hold", reason="already processed this 1-minute close")
            log_event(logger, "signal", bar_ts=last_ts, **_decision_fields(decision), size=self.state.size)
            return decision
        mark = None
        pos = self.state.open_position()
        if pos and pos.symbol:
            mark = broker.option_mark(pos.symbol)
        decision = self.process_bars(bars, mark=mark, raw_bars=raw)
        self.execute(decision, bar_ts=last_ts)
        # Short history is not a read of this close. Leave it eligible for the next poll.
        if decision.reason != "not enough 1-minute bars for 200 EMA / Supertrend":
            self.state.last_bar_ts = last_ts
            self.persist()
        return decision

    def run_forever(self) -> None:
        log_event(logger, "start", config=self.cfg.__dict__, dry_run=self.dry_run, paper=True)
        while True:
            try:
                self.step_once()
            except PaperOnlyError:
                raise
            except OptionsApiGap as exc:
                log_event(logger, "api_gap", error=str(exc))
            except Exception as exc:  # noqa: BLE001 — keep the loop alive
                log_event(logger, "error", error=str(exc))
            time.sleep(max(1.0, float(self.cfg.poll_seconds)))


def _session_date(ts) -> Optional[str]:
    if ts is None:
        return None
    stamp = pd.Timestamp(ts)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert(ET).date().isoformat()


def _opt_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _decision_fields(decision: Decision) -> dict[str, Any]:
    return {
        "action": decision.action,
        "reason": decision.reason,
        "qty": decision.qty,
        "option_type": decision.option_type,
        "signals": decision.signals,
    }


def paper_check(cfg: BotConfig) -> int:
    broker = AlpacaPaperBroker(cfg)
    snap = broker.account_snapshot()
    log_event(logger, "account", **snap)
    clock = broker.clock()
    log_event(
        logger,
        "clock",
        is_open=bool(getattr(clock, "is_open", False)),
        timestamp=str(getattr(clock, "timestamp", "")),
        next_open=str(getattr(clock, "next_open", "")),
        next_close=str(getattr(clock, "next_close", "")),
        regular_hours=in_regular_hours(cfg=cfg),
    )
    try:
        price = broker.underlying_price()
        log_event(logger, "underlying", symbol=cfg.underlying, price=price)
    except Exception as exc:  # noqa: BLE001
        log_event(logger, "api_gap", stage="underlying_price", error=str(exc))
        return 1
    try:
        call = broker.pick_near_term_contract("call")
        log_event(logger, "contract_check", **call.__dict__)
        put = broker.pick_near_term_contract("put")
        log_event(logger, "contract_check", **put.__dict__)
    except OptionsApiGap as exc:
        log_event(logger, "api_gap", stage="option_contracts", error=str(exc))
        return 1
    return 0


def simulate_once(cfg: BotConfig) -> Decision:
    """Run the engine on a synthetic QQQ series so the bot can be verified without keys."""
    tmp = Path(tempfile.mkdtemp(prefix="options_bot_sim_"))
    cfg = replace(cfg, state_path=str(tmp / "state.json"), log_path=str(tmp / "bot.log"))
    n = max(cfg.ema_length + 30, 230)
    # Last completed bar is the EMA-up cross so --simulate exercises enter_call.
    close_vals = [400.0] * (n - 1) + [401.0]
    idx = pd.date_range(end="2026-12-09 09:35", periods=n, freq="min", tz="America/New_York")
    closes = pd.Series(close_vals, index=idx)
    bars = pd.DataFrame(
        {
            "open": closes.shift(1).fillna(closes.iloc[0]),
            "high": closes + 0.4,
            "low": closes - 0.4,
            "close": closes,
            "volume": 1_000_000,
        },
        index=idx,
    )
    bot = OptionsBot(cfg, skip_broker=True, dry_run=True)
    decision = bot.process_bars(bars, mark=None)
    bot.execute(decision, bar_ts=str(bars.index[-1]))
    return decision


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="QQQ 1m EMA / Supertrend options bot (Alpaca paper only)")
    parser.add_argument("--config", default=None, help="Path to config.yaml")
    parser.add_argument("--once", action="store_true", help="Process the latest completed 1m bar and exit")
    parser.add_argument("--dry-run", action="store_true", help="Log intended orders; do not submit")
    parser.add_argument("--paper-check", action="store_true", help="Connect to Alpaca paper and print account/contracts")
    parser.add_argument("--simulate", action="store_true", help="Run the signal engine on synthetic bars (no Alpaca)")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Clear the post-take-profit halt so the bot can enter again",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    setup_logging(cfg.log_path)
    log_event(
        logger,
        "boot",
        paper=True,
        dry_run=bool(args.dry_run),
        ts=datetime.now(timezone.utc).isoformat(),
    )
    if args.simulate:
        decision = simulate_once(cfg)
        log_event(logger, "simulate_done", action=decision.action, reason=decision.reason)
        return 0
    if args.paper_check:
        return paper_check(cfg)
    bot = OptionsBot(cfg, dry_run=bool(args.dry_run))
    if args.resume:
        bot.resume()
        if not args.once:
            return 0
    if args.once:
        bot.step_once()
        return 0
    bot.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
