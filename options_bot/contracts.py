from __future__ import annotations

from typing import Iterable, Sequence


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
