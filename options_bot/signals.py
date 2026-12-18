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


def next_open_ema_entry(
    *,
    setup_open: float,
    setup_high: float,
    setup_low: float,
    setup_close: float,
    setup_ema: float,
    confirm_open: float,
    prior_close: Optional[float] = None,
    prior_ema: Optional[float] = None,
) -> Optional[tuple[str, str]]:
    """Buy after a 200 EMA bounce, rejection, or breakthrough if the next open confirms.

    The setup bar is the completed candle that tagged or crossed the EMA. The
    confirmation is the following candle's open versus that setup EMA — the line
    that was live when the next candle opened.

    Returns ("call"|"put", reason) or None.
    """
    try:
        so, sh, sl, sc = float(setup_open), float(setup_high), float(setup_low), float(setup_close)
        se, co = float(setup_ema), float(confirm_open)
    except (TypeError, ValueError):
        return None
    if any(v != v for v in (so, sh, sl, sc, se, co)):  # NaN
        return None

    opened_above = co > se
    opened_below = co < se

    # Breakthrough: setup close crossed the EMA. Next open must stay on that side.
    cross = None
    if prior_close is not None and prior_ema is not None:
        cross = ema_cross_side(prior_close, prior_ema, sc, se)
    elif so <= se and sc > se:
        cross = "above"
    elif so >= se and sc < se:
        cross = "below"
    if cross == "above" and opened_above:
        return ("call", "200 EMA breakthrough up; next candle opened above")
    if cross == "below" and opened_below:
        return ("put", "200 EMA breakthrough down; next candle opened below")
    if cross is not None:
        return None

    # Bounce: came from above, tagged the EMA, closed back above. Next open above.
    if so >= se and sl <= se and sc > se and opened_above:
        return ("call", "200 EMA bounce; next candle opened above")

    # Rejection: came from below, tagged the EMA, closed back below. Next open below.
    if so <= se and sh >= se and sc < se and opened_below:
        return ("put", "200 EMA rejection; next candle opened below")

    return None


def _et_date(ts) -> Optional[date]:
    import pandas as pd

    stamp = pd.Timestamp(ts)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert(ET).date()


def _supertrend_agrees(row, crossed: str) -> bool:
    try:
        direction = float(row["direction"])
    except (KeyError, TypeError, ValueError):
        return False
    if direction != direction:  # NaN
        return False
    if crossed == "above":
        return direction > 0
    if crossed == "below":
        return direction < 0
    return False


def had_prior_session_ema_cross(
    frame,
    side: Optional[str] = None,
    session_start_et: str = "09:30",
    require_supertrend_agree: bool = False,
) -> bool:
    """True if a bar before the last one already crossed the EMA in this ET regular session.

    When require_supertrend_agree is True, only Supertrend-confirmed crosses count, so a
    disagreing first tick does not burn the day's entry.
    """
    if frame is None or len(frame) < 3:
        return False
    session = _et_date(frame.index[-1])
    if session is None:
        return False
    hours, minutes = session_start_et.strip().split(":", 1)
    start = __import__("datetime").time(int(hours), int(minutes))
    for i in range(1, len(frame) - 1):
        if _et_date(frame.index[i]) != session:
            continue
        stamp = __import__("pandas").Timestamp(frame.index[i])
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize("UTC")
        if stamp.tz_convert(ET).time() < start:
            continue
        prev = frame.iloc[i - 1]
        cur = frame.iloc[i]
        crossed = ema_cross_side(prev["close"], prev["ema"], cur["close"], cur["ema"])
        if crossed is None:
            continue
        if side is not None and crossed != side:
            continue
        if require_supertrend_agree and not _supertrend_agrees(cur, crossed):
            continue
        return True
    return False


def had_prior_session_ema_up_cross(frame) -> bool:
    return had_prior_session_ema_cross(frame, side="above")
