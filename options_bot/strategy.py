from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from options_bot.config import BotConfig
from options_bot.levels import level_exit_reason
from options_bot.signals import ema_cross_side, next_open_ema_entry
from options_bot.sizing import size_after_pnl


@dataclass
class OpenPosition:
    option_type: str  # "call" or "put"
    qty: int
    entry_price: float
    symbol: str = ""


@dataclass
class Decision:
    action: str
    reason: str
    qty: int = 0
    option_type: Optional[str] = None
    signals: dict[str, Any] = field(default_factory=dict)

    @property
    def opens(self) -> bool:
        return self.action in {"enter_call", "enter_put", "flip_to_puts", "flip_to_calls"}

    @property
    def closes(self) -> bool:
        return self.action in {
            "take_profit",
            "supertrend_exit",
            "signal_exit",
            "level_exit",
            "session_exit",
            "flip_to_puts",
            "flip_to_calls",
        }


def position_pnl(position: OpenPosition, mark: float, multiplier: int = 100) -> float:
    """Dollar PnL on a long options position (premium * 100 * qty)."""
    return (float(mark) - float(position.entry_price)) * float(multiplier) * int(position.qty)


def take_profit_hit(pnl: float, take_profit_dollars: float) -> bool:
    return pnl >= float(take_profit_dollars)


def evaluate(
    *,
    prev_close: float,
    close: float,
    prev_ema: float,
    ema: float,
    prev_ema_fast: Optional[float] = None,
    ema_fast: Optional[float] = None,
    low: float,
    high: float,
    open: Optional[float] = None,
    prev_open: Optional[float] = None,
    prev_high: Optional[float] = None,
    prev_low: Optional[float] = None,
    prev2_close: Optional[float] = None,
    prev2_ema: Optional[float] = None,
    st_direction: Optional[float],
    prev_st_direction: Optional[float],
    st_lower: Optional[float],
    st_upper: Optional[float],
    position: Optional[OpenPosition],
    mark: Optional[float],
    size: int,
    cfg: BotConfig,
    allow_exits: bool = True,
    profits_secured: bool = False,
    allow_new_entry: bool = True,
    in_entry_window: bool = True,
    session_flatten: bool = False,
    premarket_high: Optional[float] = None,
    premarket_low: Optional[float] = None,
    done_for_day: bool = False,
    losses_today: int = 0,
) -> Decision:
    """Decide one action from a completed 1-minute bar.

    Buy when the 1m close crosses the 200 EMA, or when the prior bar bounced,
    rejected, or broke through the 200 EMA and this bar opened on that side.
    Sell when it crosses the 5 EMA against the open option. A same-bar 200
    cross the other way buys that side. Flatten at the session close.
    Supertrend does not open or close a trade.
    """
    cross = ema_cross_side(prev_close, prev_ema, close, ema)
    fast_cross = (
        ema_cross_side(prev_close, prev_ema_fast, close, ema_fast)
        if prev_ema_fast is not None and ema_fast is not None
        else None
    )
    st_flip = _st_flip(prev_st_direction, st_direction)
    tag_lower = _tagged(low, st_lower, below=True)
    tag_high = _tagged(high, st_upper, below=False)
    st_bullish = st_direction is not None and float(st_direction) > 0
    st_bearish = st_direction is not None and float(st_direction) < 0

    signals: dict[str, Any] = {
        "ema_cross": cross,
        "ema_open_confirm": None,
        "ema_fast_cross": fast_cross,
        "open": open,
        "close": close,
        "ema": ema,
        "ema_fast": ema_fast,
        "st_direction": st_direction,
        "st_flip": st_flip,
        "st_tag_lower": tag_lower,
        "st_tag_high": tag_high,
        "size": size,
        "profits_secured": profits_secured,
        "premarket_high": premarket_high,
        "premarket_low": premarket_low,
        "in_entry_window": in_entry_window,
        "session_flatten": session_flatten,
    }

    pnl: Optional[float] = None
    losing: Optional[bool] = None
    if position is not None and mark is not None:
        pnl = position_pnl(position, mark, cfg.option_multiplier)
        losing = pnl < 0
        signals["mark"] = mark
        signals["pnl"] = pnl
        signals["losing"] = losing
        signals["position_type"] = position.option_type
        signals["position_qty"] = position.qty

    if position is not None and allow_exits:
        if session_flatten:
            return Decision(
                action="session_exit",
                reason="regular session ending; flatten, no overnight hold",
                qty=position.qty,
                option_type=position.option_type,
                signals=signals,
            )

        if (
            cfg.use_take_profit
            and pnl is not None
            and take_profit_hit(pnl, cfg.take_profit_dollars)
        ):
            return Decision(
                action="take_profit",
                reason=f"position pnl ${pnl:.2f} >= ${cfg.take_profit_dollars:.2f} take profit",
                qty=position.qty,
                option_type=position.option_type,
                signals=signals,
            )

        if cfg.use_premarket_levels:
            why = level_exit_reason(
                position.option_type,
                high=high,
                low=low,
                prev_close=prev_close,
                premarket_high=premarket_high,
                premarket_low=premarket_low,
            )
            if why:
                return Decision(
                    action="level_exit",
                    reason=why,
                    qty=position.qty,
                    option_type=position.option_type,
                    signals=signals,
                )

        fast_exit = _fast_ema_exit(
            position,
            fast_cross=fast_cross,
            slow_cross=cross,
            pnl=pnl,
            cfg=cfg,
            signals=signals,
            losses_today=losses_today,
        )
        if fast_exit is not None:
            return fast_exit

        return Decision(action="hold", reason="in position; no 5 EMA cross", signals=signals)

    if position is not None:
        return Decision(action="hold", reason="in position; exits skipped this bar", signals=signals)

    if profits_secured:
        return Decision(
            action="hold",
            reason="profits secured; stopped trading until --resume",
            signals=signals,
        )

    if done_for_day:
        return Decision(
            action="hold",
            reason="done for the day (green, or lost at max size)",
            signals=signals,
        )

    if not allow_new_entry:
        return Decision(
            action="hold",
            reason="already used today's first EMA cross; waiting for next session",
            signals=signals,
        )

    if not in_entry_window:
        return Decision(
            action="hold",
            reason="outside regular hours (8:30 CT–close); no new entries",
            signals=signals,
        )

    if session_flatten:
        return Decision(
            action="hold",
            reason="session ending; no new entries overnight",
            signals=signals,
        )

    if cross == "above":
        if cfg.require_supertrend_agree_on_entry and not st_bullish:
            return Decision(
                action="hold",
                reason="EMA crossed above 200 but Supertrend is not bullish (entry agreement required)",
                signals=signals,
            )
        return Decision(
            action="enter_call",
            reason="open window: 1m close crossed above 200 EMA",
            qty=size,
            option_type="call",
            signals=signals,
        )

    if cross == "below":
        if cfg.require_supertrend_agree_on_entry and not st_bearish:
            return Decision(
                action="hold",
                reason="EMA crossed below 200 but Supertrend is not bearish (entry agreement required)",
                signals=signals,
            )
        return Decision(
            action="enter_put",
            reason="open window: 1m close crossed below 200 EMA",
            qty=size,
            option_type="put",
            signals=signals,
        )

    confirm = None
    if (
        open is not None
        and prev_open is not None
        and prev_high is not None
        and prev_low is not None
    ):
        confirm = next_open_ema_entry(
            setup_open=prev_open,
            setup_high=prev_high,
            setup_low=prev_low,
            setup_close=prev_close,
            setup_ema=prev_ema,
            confirm_open=open,
            prior_close=prev2_close,
            prior_ema=prev2_ema,
        )
    if confirm is not None:
        side, why = confirm
        signals["ema_open_confirm"] = side
        if side == "call":
            if cfg.require_supertrend_agree_on_entry and not st_bullish:
                return Decision(
                    action="hold",
                    reason=f"{why}, but Supertrend is not bullish (entry agreement required)",
                    signals=signals,
                )
            return Decision(
                action="enter_call",
                reason=f"open window: {why}",
                qty=size,
                option_type="call",
                signals=signals,
            )
        if cfg.require_supertrend_agree_on_entry and not st_bearish:
            return Decision(
                action="hold",
                reason=f"{why}, but Supertrend is not bearish (entry agreement required)",
                signals=signals,
            )
        return Decision(
            action="enter_put",
            reason=f"open window: {why}",
            qty=size,
            option_type="put",
            signals=signals,
        )

    return Decision(
        action="hold",
        reason="flat; waiting for 200 EMA cross, bounce, rejection, or breakthrough",
        signals=signals,
    )


def _fast_ema_exit(
    position: OpenPosition,
    *,
    fast_cross: Optional[str],
    slow_cross: Optional[str],
    pnl: Optional[float],
    cfg: BotConfig,
    signals: dict[str, Any],
    losses_today: int = 0,
) -> Optional[Decision]:
    """Sell when the close crosses the 5 EMA against the option.

    If that same bar also closes through the 200 EMA, buy the other side.
    """
    if position.option_type == "call" and fast_cross == "below":
        if slow_cross == "below":
            next_qty = size_after_pnl(
                position.qty,
                pnl or 0.0,
                take_profit_dollars=cfg.take_profit_dollars,
                starting_contracts=cfg.starting_contracts,
                max_contracts=cfg.max_contracts,
                losses_today=losses_today,
            )
            return Decision(
                action="flip_to_puts",
                reason=(
                    "1m close crossed below the 5 EMA and the 200 EMA; "
                    f"sell calls and buy {next_qty} 2-strike OTM put(s)"
                ),
                qty=next_qty,
                option_type="put",
                signals=signals,
            )
        return Decision(
            action="signal_exit",
            reason="1m close crossed below the 5 EMA",
            qty=position.qty,
            option_type=position.option_type,
            signals=signals,
        )

    if position.option_type == "put" and fast_cross == "above":
        if slow_cross == "above":
            next_qty = size_after_pnl(
                position.qty,
                pnl or 0.0,
                take_profit_dollars=cfg.take_profit_dollars,
                starting_contracts=cfg.starting_contracts,
                max_contracts=cfg.max_contracts,
                losses_today=losses_today,
            )
            return Decision(
                action="flip_to_calls",
                reason=(
                    "1m close crossed above the 5 EMA and the 200 EMA; "
                    f"sell puts and buy {next_qty} 2-strike OTM call(s)"
                ),
                qty=next_qty,
                option_type="call",
                signals=signals,
            )
        return Decision(
            action="signal_exit",
            reason="1m close crossed above the 5 EMA",
            qty=position.qty,
            option_type=position.option_type,
            signals=signals,
        )
    return None


def _st_flip(prev_dir: Optional[float], direction: Optional[float]) -> Optional[str]:
    if prev_dir is None or direction is None:
        return None
    try:
        p, d = float(prev_dir), float(direction)
    except (TypeError, ValueError):
        return None
    if p > 0 and d < 0:
        return "bearish"
    if p < 0 and d > 0:
        return "bullish"
    return None


def _tagged(price: float, line: Optional[float], *, below: bool) -> bool:
    if line is None:
        return False
    try:
        px, ln = float(price), float(line)
    except (TypeError, ValueError):
        return False
    if below:
        return px <= ln
    return px >= ln
