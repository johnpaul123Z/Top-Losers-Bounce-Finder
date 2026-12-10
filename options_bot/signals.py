from __future__ import annotations

from typing import Optional


def crossed_above(prev_price: float, prev_line: float, price: float, line: float) -> bool:
    """True when price closes across a line from below-or-equal to strictly above."""
    if any(v is None for v in (prev_price, prev_line, price, line)):
        return False
    try:
        return float(prev_price) <= float(prev_line) and float(price) > float(line)
    except (TypeError, ValueError):
        return False


def crossed_below(prev_price: float, prev_line: float, price: float, line: float) -> bool:
    """True when price closes across a line from above-or-equal to strictly below."""
    if any(v is None for v in (prev_price, prev_line, price, line)):
        return False
    try:
        return float(prev_price) >= float(prev_line) and float(price) < float(line)
    except (TypeError, ValueError):
        return False


def ema_cross_side(
    prev_close: float,
    prev_ema: float,
    close: float,
    ema: float,
) -> Optional[str]:
    """Return 'above', 'below', or None for a 1-minute close vs EMA."""
    if crossed_above(prev_close, prev_ema, close, ema):
        return "above"
    if crossed_below(prev_close, prev_ema, close, ema):
        return "below"
    return None
