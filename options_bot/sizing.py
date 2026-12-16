from __future__ import annotations


def _build_ladder() -> tuple[int, ...]:
    """Losing-streak sizes: 1, 2, 4, 8, 16, then 20 for every further loss."""
    steps: list[int] = []
    size = 1
    while size < 20:
        steps.append(size)
        size *= 2
    steps.append(20)
    return tuple(steps)


SIZE_LADDER = _build_ladder()


def ladder_size(losses_today: int) -> int:
    """Contracts for the next trade after this many losing exits today. Stays at 20."""
    index = max(0, int(losses_today))
    if index >= len(SIZE_LADDER):
        return SIZE_LADDER[-1]
    return SIZE_LADDER[index]


def next_size(
    current_size: int,
    *,
    last_was_loss: bool,
    hit_take_profit: bool,
    starting_contracts: int = 1,
    max_contracts: int = 20,
    losses_today: int = 0,
) -> int:
    """Size for the next order after a closed trade.

    losses_today counts losses already booked before this trade.
    A loss steps to the next rung. A take-profit or a flat result does not.
    """
    del current_size, starting_contracts
    if hit_take_profit:
        size = ladder_size(0)
    elif last_was_loss:
        size = ladder_size(losses_today + 1)
    else:
        size = ladder_size(losses_today)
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
    max_contracts: int = 20,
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
