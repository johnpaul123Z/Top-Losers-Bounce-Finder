from __future__ import annotations


def next_size(
    current_size: int,
    *,
    last_was_loss: bool,
    hit_take_profit: bool,
    starting_contracts: int = 1,
    max_contracts: int = 20,
) -> int:
    """Martingale size after a closed trade.

    - Winning take-profit (+$100) resets to starting_contracts.
    - A losing exit doubles. max_contracts of 0 means no cap.
    - Any other result (small winner, breakeven) keeps current_size.
    """
    start = max(1, int(starting_contracts))
    cap = int(max_contracts)
    capped = cap > 0
    if capped:
        cap = max(start, cap)
    size = max(start, int(current_size))
    if hit_take_profit:
        return start
    if last_was_loss:
        doubled = size * 2
        return min(doubled, cap) if capped else doubled
    return min(size, cap) if capped else size


def size_after_pnl(
    current_size: int,
    pnl: float,
    *,
    take_profit_dollars: float = 100.0,
    starting_contracts: int = 1,
    max_contracts: int = 20,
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
