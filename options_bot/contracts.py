from __future__ import annotations

import re
from datetime import date
from typing import Iterable, Sequence

OCC_RE = re.compile(r"^([A-Z]+)(\d{6})([CP])(\d{8})$")


def _unique_sorted(strikes: Iterable[float]) -> list[float]:
    return sorted({float(s) for s in strikes})


def nearest_atm(strikes: Sequence[float], spot: float) -> float:
    if not strikes:
        raise ValueError("No strikes provided")
    spot = float(spot)
    return min(_unique_sorted(strikes), key=lambda s: (abs(s - spot), s))


def otm_call_strike(strikes: Sequence[float], spot: float, steps: int = 1) -> float:
    """First (or Nth) call strike strictly above spot. Falls back toward ATM if needed."""
    steps = max(1, int(steps))
    above = [s for s in _unique_sorted(strikes) if s > float(spot)]
    if above:
        return above[min(steps, len(above)) - 1]
    return nearest_atm(strikes, spot)


def otm_put_strike(strikes: Sequence[float], spot: float, steps: int = 1) -> float:
    """First (or Nth) put strike strictly below spot. Falls back toward ATM if needed."""
    steps = max(1, int(steps))
    below = [s for s in reversed(_unique_sorted(strikes)) if s < float(spot)]
    if below:
        return below[min(steps, len(below)) - 1]
    return nearest_atm(strikes, spot)


def pick_strike(
    strikes: Sequence[float],
    spot: float,
    option_type: str,
    *,
    mode: str = "atm",
    otm_steps: int = 1,
) -> float:
    option_type = option_type.lower()
    mode = (mode or "atm").lower()
    if mode == "otm":
        if option_type == "call":
            return otm_call_strike(strikes, spot, otm_steps)
        if option_type == "put":
            return otm_put_strike(strikes, spot, otm_steps)
        raise ValueError("option_type must be call or put")
    return nearest_atm(strikes, spot)


def strike_mode_for(option_type: str, call_mode: str, put_mode: str) -> str:
    return put_mode if option_type.lower() == "put" else call_mode


def is_option_symbol(symbol: str) -> bool:
    compact = str(symbol or "").replace(" ", "").upper()
    return bool(OCC_RE.match(compact))


def parse_occ(symbol: str) -> dict:
    compact = str(symbol or "").replace(" ", "").upper()
    match = OCC_RE.match(compact)
    if not match:
        return {
            "symbol": compact,
            "underlying": compact,
            "expiration": None,
            "option_type": None,
            "strike": None,
        }
    root, yymmdd, cp, strike_raw = match.groups()
    year = 2000 + int(yymmdd[0:2])
    month = int(yymmdd[2:4])
    day = int(yymmdd[4:6])
    try:
        expiration = date(year, month, day).isoformat()
    except ValueError:
        expiration = None
    return {
        "symbol": compact,
        "underlying": root,
        "expiration": expiration,
        "option_type": "call" if cp == "C" else "put",
        "strike": int(strike_raw) / 1000.0,
    }
