from __future__ import annotations


def next_size(
    current_size: int,
    *,
    last_was_loss: bool,
    hit_take_profit: bool,
    starting_contracts: int = 1,
    max_contracts: int = 100,
) -> int:
    """Martingale size after a closed trade.

    - Winning take-profit (+$100) resets to starting_contracts.
    - A losing exit doubles, capped at max_contracts.
    - Any other result (small winner, breakeven) keeps current_size.
    """
    start = max(1, int(starting_contracts))
    cap = max(start, int(max_contracts))
    size = max(start, int(current_size))
    if hit_take_profit:
        return start
    if last_was_loss:
        return min(size * 2, cap)
    return min(size, cap)


def size_after_pnl(
    current_size: int,
    pnl: float,
    *,
    take_profit_dollars: float = 100.0,
    starting_contracts: int = 1,
    max_contracts: int = 100,
) -> int:
    hit_tp = pnl >= take_profit_dollars
    last_was_loss = pnl < 0
    return next_size(
        current_size,
        last_was_loss=last_was_loss,
        hit_take_profit=hit_tp,
        starting_contracts=starting_contracts,
        max_contracts=max_contracts,
    )
