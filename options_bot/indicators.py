from __future__ import annotations

import numpy as np
import pandas as pd


def ema(close: pd.Series, length: int) -> pd.Series:
    if length < 1:
        raise ValueError("EMA length must be >= 1")
    return close.astype(float).ewm(span=length, adjust=False).mean()


def wilder_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False).mean()


def supertrend(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 10,
    multiplier: float = 3.0,
) -> pd.DataFrame:
    """Standard Supertrend (ATR period 10, multiplier 1 by default).

    direction: 1 = bullish (line is support / lower), -1 = bearish (line is resistance / high).
    """
    if period < 1:
        raise ValueError("Supertrend ATR period must be >= 1")
    high = high.astype(float)
    low = low.astype(float)
    close = close.astype(float)
    atr = wilder_atr(high, low, close, period)
    hl2 = (high + low) / 2.0
    basic_upper = hl2 + multiplier * atr
    basic_lower = hl2 - multiplier * atr

    n = len(close)
    final_upper = np.full(n, np.nan)
    final_lower = np.full(n, np.nan)
    st = np.full(n, np.nan)
    direction = np.full(n, np.nan)

    bu = basic_upper.to_numpy()
    bl = basic_lower.to_numpy()
    c = close.to_numpy()

    for i in range(n):
        if np.isnan(bu[i]) or np.isnan(bl[i]):
            continue
        if i == 0 or np.isnan(final_upper[i - 1]):
            final_upper[i] = bu[i]
            final_lower[i] = bl[i]
            direction[i] = 1.0
            st[i] = final_lower[i]
            continue

        prev_fu = final_upper[i - 1]
        prev_fl = final_lower[i - 1]
        prev_close = c[i - 1]
        final_upper[i] = bu[i] if (bu[i] < prev_fu or prev_close > prev_fu) else prev_fu
        final_lower[i] = bl[i] if (bl[i] > prev_fl or prev_close < prev_fl) else prev_fl

        prev_dir = direction[i - 1]
        if prev_dir >= 0:
            if c[i] < final_lower[i]:
                direction[i] = -1.0
                st[i] = final_upper[i]
            else:
                direction[i] = 1.0
                st[i] = final_lower[i]
        else:
            if c[i] > final_upper[i]:
                direction[i] = 1.0
                st[i] = final_lower[i]
            else:
                direction[i] = -1.0
                st[i] = final_upper[i]

    return pd.DataFrame(
        {
            "supertrend": st,
            "direction": direction,
            "lower": final_lower,
            "upper": final_upper,
            "atr": atr.to_numpy(),
        },
        index=close.index,
    )


def add_indicators(
    bars: pd.DataFrame,
    *,
    ema_length: int = 200,
    ema_exit_length: int = 5,
    atr_period: int = 10,
    multiplier: float = 3.0,
) -> pd.DataFrame:
    """200 EMA, 5 EMA, and Supertrend on every 1-minute close in `bars`.

    Pass the full session — premarket, regular hours, after-hours, and
    overnight — so the averages match a continuous chart. Do not drop
    those bars before calling this.
    """
    out = bars.copy()
    close = out["close"]
    out["ema"] = ema(close, ema_length)
    out["ema_fast"] = ema(close, ema_exit_length)
    st = supertrend(out["high"], out["low"], close, period=atr_period, multiplier=multiplier)
    return out.join(st)
