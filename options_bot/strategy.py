from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from options_bot.config import BotConfig
from options_bot.levels import level_exit_reason
from options_bot.signals import ema_cross_side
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
    low: float,
    high: float,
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
) -> Decision:
    """Decide one action from a completed 1-minute bar.

    Entry: 1m EMA cross in regular hours (9:30–16:00 ET / 8:30 CT–close).
    Up-cross buys calls; down-cross buys puts. Supertrend is not used to enter.
    Supertrend flip/tag exits. Flatten at the session close; no overnight holds.
    No $100 take-profit and no premarket high/low sells. A winning EMA cross does
    not sell. A losing opposite EMA cross sells and reverses.
    """
    cross = ema_cross_side(prev_close, prev_ema, close, ema)
    st_flip = _st_flip(prev_st_direction, st_direction)
    tag_lower = _tagged(low, st_lower, below=True)
    tag_high = _tagged(high, st_upper, below=False)
    st_bullish = st_direction is not None and float(st_direction) > 0
    st_bearish = st_direction is not None and float(st_direction) < 0

    signals: dict[str, Any] = {
        "ema_cross": cross,
        "close": close,
        "ema": ema,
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

        if losing and not profits_secured:
            if position.option_type == "call" and cross == "below":
                next_qty = size_after_pnl(
                    position.qty,
                    pnl or 0.0,
                    take_profit_dollars=cfg.take_profit_dollars,
                    starting_contracts=cfg.starting_contracts,
                    max_contracts=cfg.max_contracts,
                    size_step=cfg.size_step,
                )
                return Decision(
                    action="flip_to_puts",
                    reason=(
                        "losing call and 1m close crossed down through 200 EMA; "
                        f"reverse into {next_qty} 2-strike OTM put(s) (+{cfg.size_step})"
                    ),
                    qty=next_qty,
                    option_type="put",
                    signals=signals,
                )

            if position.option_type == "put" and cross == "above":
                next_qty = size_after_pnl(
                    position.qty,
                    pnl or 0.0,
                    take_profit_dollars=cfg.take_profit_dollars,
                    starting_contracts=cfg.starting_contracts,
                    max_contracts=cfg.max_contracts,
                    size_step=cfg.size_step,
                )
                return Decision(
                    action="flip_to_calls",
                    reason=(
                        "losing put and 1m close crossed up through 200 EMA; "
                        f"reverse into {next_qty} 2-strike OTM call(s) (+{cfg.size_step})"
                    ),
                    qty=next_qty,
                    option_type="call",
                    signals=signals,
                )

        if position.option_type == "call" and (st_flip == "bearish" or tag_lower):
            why = "Supertrend flipped bearish" if st_flip == "bearish" else "price tagged Supertrend lower/support"
            return Decision(
                action="supertrend_exit",
                reason=f"{why} while long calls",
                qty=position.qty,
                option_type=position.option_type,
                signals=signals,
            )

        if position.option_type == "put" and (st_flip == "bullish" or tag_high):
            why = "Supertrend flipped bullish" if st_flip == "bullish" else "price tagged Supertrend high/resistance"
            return Decision(
                action="supertrend_exit",
                reason=f"{why} while long puts",
                qty=position.qty,
                option_type=position.option_type,
                signals=signals,
            )

        return Decision(action="hold", reason="in position; no exit", signals=signals)

    if position is not None:
        return Decision(action="hold", reason="in position; exits skipped this bar", signals=signals)

    if profits_secured:
        return Decision(
            action="hold",
            reason="profits secured; stopped trading until --resume",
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

    return Decision(action="hold", reason="flat; waiting for EMA cross in the opening window", signals=signals)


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
