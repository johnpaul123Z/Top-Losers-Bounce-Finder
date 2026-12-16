from __future__ import annotations

from functools import lru_cache

DEFAULT_MAX_CONTRACTS = 30


@lru_cache(maxsize=None)
def build_ladder(cap: int) -> tuple[int, ...]:
    """Losing-streak sizes: 1, 2, 4, 8, 16, then the cap for every further loss."""
    cap = max(1, int(cap))
    steps: list[int] = []
    size = 1
    while size < cap:
        steps.append(size)
        size *= 2
    steps.append(cap)
    return tuple(steps)


SIZE_LADDER = build_ladder(DEFAULT_MAX_CONTRACTS)


def ladder_size(losses_today: int, max_contracts: int = DEFAULT_MAX_CONTRACTS) -> int:
    """Contracts for the next trade after this many losing exits today. Stays at the cap."""
    cap = int(max_contracts) if int(max_contracts) > 0 else DEFAULT_MAX_CONTRACTS
    ladder = build_ladder(cap)
    index = max(0, int(losses_today))
    if index >= len(ladder):
        return ladder[-1]
    return ladder[index]


def next_size(
    current_size: int,
    *,
    last_was_loss: bool,
    hit_take_profit: bool,
    starting_contracts: int = 1,
    max_contracts: int = DEFAULT_MAX_CONTRACTS,
    losses_today: int = 0,
) -> int:
    """Size for the next order after a closed trade.

    losses_today counts losses already booked before this trade.
    A loss steps to the next rung. A take-profit or a flat result does not.
    """
    del current_size, starting_contracts
    if hit_take_profit:
        size = ladder_size(0, max_contracts)
    elif last_was_loss:
        size = ladder_size(losses_today + 1, max_contracts)
    else:
        size = ladder_size(losses_today, max_contracts)
    cap = int(max_contracts)
    if cap > 0:
        size = min(size, cap)
    return size


def size_after_pnl(
    current_size: int,
    pnl: float,
    *,
    take_profit_dollars: float = 100.0,
    starting_contracts: int = 1,
    max_contracts: int = DEFAULT_MAX_CONTRACTS,
    losses_today: int = 0,
) -> int:
    hit_tp = pnl >= take_profit_dollars
    last_was_loss = pnl < 0
    return next_size(
        current_size,
        last_was_loss=last_was_loss,
        hit_take_profit=hit_tp,
        starting_contracts=starting_contracts,
        max_contracts=max_contracts,
        losses_today=losses_today,
    )
