from __future__ import annotations

import math
from functools import lru_cache

# 0 means a losing reverse keeps growing. A positive cap stops at that size.
DEFAULT_MAX_CONTRACTS = 0
# After a losing exit, the next whole-contract size is the ceiling of size × 1.25.
SIZE_GROWTH = 1.25


def grow_size(size: int, growth: float = SIZE_GROWTH) -> int:
    """Whole contracts after one losing exit."""
    size = max(1, int(size))
    if float(growth) == SIZE_GROWTH:
        grown = (size * 5 + 3) // 4
    else:
        grown = math.ceil(size * float(growth) - 1e-12)
    return max(size + 1, grown)


@lru_cache(maxsize=None)
def build_ladder(cap: int) -> tuple[int, ...]:
    """Losing-streak sizes: 1, 2, 3, 4, 5, 7, ... then the cap for every further loss."""
    cap = max(1, int(cap))
    steps: list[int] = []
    size = 1
    while size < cap:
        steps.append(size)
        size = grow_size(size)
    steps.append(cap)
    return tuple(steps)


def ladder_size(losses_today: int, max_contracts: int = DEFAULT_MAX_CONTRACTS) -> int:
    """Contracts for the next trade after this many losing exits today.

    With no cap, each loss grows the size by 1.25x, rounded up to a whole
    contract: 1, 2, 3, 4, 5, 7, 9, 12, 15, 19, ...
    """
    size = 1
    cap = int(max_contracts)
    for _ in range(max(0, int(losses_today))):
        if cap > 0 and size >= cap:
            return cap
        size = grow_size(size)
    if cap > 0:
        return min(size, cap)
    return size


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
