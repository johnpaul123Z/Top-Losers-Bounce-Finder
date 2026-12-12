from __future__ import annotations

from datetime import date, datetime, time
from typing import Optional
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def _parse_hhmm(value: str) -> time:
    hours, minutes = value.strip().split(":", 1)
    return time(int(hours), int(minutes))


def et_stamp(ts) -> datetime:
    import pandas as pd

    stamp = pd.Timestamp(ts)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert(ET).to_pydatetime()


def in_entry_window(ts, session_start_et: str, entry_window_end_et: str) -> bool:
    stamp = et_stamp(ts)
    if stamp.weekday() >= 5:
        return False
    start = _parse_hhmm(session_start_et)
    end = _parse_hhmm(entry_window_end_et)
    return start <= stamp.time() < end


def is_session_flatten(ts, flatten_et: str = "15:59") -> bool:
    """True on the last regular-hours minute(s); flatten so nothing is held overnight."""
    stamp = et_stamp(ts)
    if stamp.weekday() >= 5:
        return False
    return stamp.time() >= _parse_hhmm(flatten_et)


def premarket_high_low(
    bars,
    session_date: date,
    *,
    premarket_start_et: str = "04:00",
    session_start_et: str = "09:30",
) -> tuple[Optional[float], Optional[float]]:
    """High/low of today's premarket (default 04:00–09:30 ET)."""
    if bars is None or getattr(bars, "empty", True):
        return None, None
    start = _parse_hhmm(premarket_start_et)
    end = _parse_hhmm(session_start_et)
    highs: list[float] = []
    lows: list[float] = []
    for ts, row in bars.iterrows():
        stamp = et_stamp(ts)
        if stamp.date() != session_date:
            continue
        if start <= stamp.time() < end:
            highs.append(float(row["high"]))
            lows.append(float(row["low"]))
    if not highs:
        return None, None
    return max(highs), min(lows)


def level_exit_reason(
    option_type: str,
    *,
    high: float,
    low: float,
    prev_close: float,
    premarket_high: Optional[float],
    premarket_low: Optional[float],
) -> Optional[str]:
    """Sell when QQQ tags premarket high/low from the trade's side.

    Calls: target premarket high from below; stop at premarket low.
    Puts: target premarket low from above; stop at premarket high.
    If price is already through the target, that target is not used.
    """
    side = (option_type or "").lower()
    if side == "call":
        if premarket_low is not None and low <= premarket_low:
            return f"tagged premarket low ${premarket_low:.2f} (stop)"
        if premarket_high is not None and prev_close < premarket_high <= high:
            return f"tagged premarket high ${premarket_high:.2f} (target)"
    if side == "put":
        if premarket_high is not None and high >= premarket_high:
            return f"tagged premarket high ${premarket_high:.2f} (stop)"
        if premarket_low is not None and prev_close > premarket_low >= low:
            return f"tagged premarket low ${premarket_low:.2f} (target)"
    return None
