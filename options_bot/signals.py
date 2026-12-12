from __future__ import annotations

from datetime import date
from typing import Optional

from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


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


def _et_date(ts) -> Optional[date]:
    import pandas as pd

    stamp = pd.Timestamp(ts)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert(ET).date()


def had_prior_session_ema_up_cross(frame) -> bool:
    """True if a bar before the last one already crossed above the EMA in this ET session."""
    if frame is None or len(frame) < 3:
        return False
    session = _et_date(frame.index[-1])
    if session is None:
        return False
    for i in range(1, len(frame) - 1):
        if _et_date(frame.index[i]) != session:
            continue
        prev = frame.iloc[i - 1]
        cur = frame.iloc[i]
        if ema_cross_side(prev["close"], prev["ema"], cur["close"], cur["ema"]) == "above":
            return True
    return False
