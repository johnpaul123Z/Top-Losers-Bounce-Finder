"""Paper-only option mark model for the QQQ backtest.

Historical 1-minute QQQ bars do not include option prints. Marks are
Black-Scholes mids on a $1 strike grid (2-strike OTM, Friday expiry).
This is not a fill, not live trading, and not Alpaca options data.
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta

from options_bot.contracts import pick_strike
from options_bot.levels import et_stamp

SESSION_END_ET = time(16, 0)
MIN_PREMIUM = 0.01
STRIKE_STEP = 1.0
STRIKE_PAD = 40.0


def next_friday(day: date) -> date:
    return day + timedelta(days=(4 - day.weekday()) % 7)


def pick_expiration(now_et: datetime, *, zero_dte_cutoff_et: str = "15:00", max_dte: int = 10) -> date:
    """Nearest Friday expiry, skipping 0DTE after the cutoff (matches the paper bot)."""
    today = now_et.date() if hasattr(now_et, "date") else now_et
    if isinstance(now_et, datetime):
        today = now_et.date()
        clock = now_et.time()
    else:
        clock = time(9, 31)
    hours, minutes = zero_dte_cutoff_et.strip().split(":", 1)
    cutoff = time(int(hours), int(minutes))
    expiry = next_friday(today)
    if expiry == today and clock >= cutoff:
        expiry = expiry + timedelta(days=7)
    limit = today + timedelta(days=max(1, int(max_dte)))
    if expiry > limit:
        expiry = limit
    return expiry


def strike_grid(spot: float, *, step: float = STRIKE_STEP, pad: float = STRIKE_PAD) -> list[float]:
    spot = float(spot)
    lo = math.floor((spot - pad) / step) * step
    hi = math.ceil((spot + pad) / step) * step
    n = int(round((hi - lo) / step)) + 1
    return [round(lo + i * step, 2) for i in range(n)]


def otm_strike(spot: float, option_type: str, *, otm_steps: int = 2) -> float:
    return pick_strike(
        strike_grid(spot),
        spot,
        option_type,
        mode="otm",
        otm_steps=otm_steps,
    )


def years_to_expiry(now_et: datetime, expiration: date) -> float:
    """Fraction of a year until 16:00 ET on expiration day. Zero at or after the close."""
    stamp = now_et if now_et.tzinfo else now_et.replace(tzinfo=et_stamp(now_et).tzinfo)
    end = datetime.combine(expiration, SESSION_END_ET, tzinfo=stamp.tzinfo)
    seconds = (end - stamp).total_seconds()
    if seconds <= 0:
        return 0.0
    return seconds / (365.0 * 24.0 * 3600.0)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def black_scholes(
    spot: float,
    strike: float,
    years: float,
    iv: float,
    *,
    call: bool,
    rate: float = 0.0,
) -> float:
    s, k = float(spot), float(strike)
    if s <= 0 or k <= 0:
        return MIN_PREMIUM
    if years <= 0:
        intrinsic = max(s - k, 0.0) if call else max(k - s, 0.0)
        return max(intrinsic, MIN_PREMIUM)
    vol = max(float(iv), 1e-6)
    sqrt_t = math.sqrt(years)
    d1 = (math.log(s / k) + (rate + 0.5 * vol * vol) * years) / (vol * sqrt_t)
    d2 = d1 - vol * sqrt_t
    if call:
        price = s * _norm_cdf(d1) - k * math.exp(-rate * years) * _norm_cdf(d2)
    else:
        price = k * math.exp(-rate * years) * _norm_cdf(-d2) - s * _norm_cdf(-d1)
    return max(price, MIN_PREMIUM)


def option_mark(
    spot: float,
    option_type: str,
    *,
    strike: float,
    now_et: datetime,
    expiration: date,
    iv: float = 0.20,
) -> float:
    call = option_type.lower() == "call"
    years = years_to_expiry(now_et, expiration)
    return black_scholes(spot, strike, years, iv, call=call)


def settle_intrinsic(spot: float, option_type: str, strike: float) -> float:
    if option_type.lower() == "call":
        return max(float(spot) - float(strike), MIN_PREMIUM)
    return max(float(strike) - float(spot), MIN_PREMIUM)


def occ_symbol(underlying: str, expiration: date, option_type: str, strike: float) -> str:
    cp = "C" if option_type.lower() == "call" else "P"
    strike_int = int(round(float(strike) * 1000))
    return f"{underlying.upper()}{expiration.strftime('%y%m%d')}{cp}{strike_int:08d}"
