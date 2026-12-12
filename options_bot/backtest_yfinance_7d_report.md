# QQQ options paper backtest — yfinance 7d

Ran **2026-12-11, 11:38 PM CT**. Paper only. No orders. Live trading disabled. Not merged.

Source: **yfinance** 1-minute QQQ, regular hours. **2,730 bars** from **Dec 3, 2026 8:30 AM CT** through **Dec 11, 2026 2:59 PM CT** (seven RTH sessions: Dec 3, 4, 5, 8, 9, 10, 11).

Rules replayed: 200 EMA entries in 8:30–9:00 CT; take-profit **only** via Supertrend 7×1 if winning; take-loss **only** via 200 EMA opposite cross if losing (reverse / martingale).

Option marks are **Black-Scholes** (IV 20%, 2-strike OTM, $1 grid, Friday expiry), not historical option prints.

## Headline

| | |
|---|---|
| Closed trades | **5** |
| Wins | **3 / 5 (60%)** |
| Supertrend take-profits | 3 |
| EMA reverse stops | 2 |
| Expiry settlements | 0 |
| Realized P/L | **+$360.03** |
| Open P/L | $0.00 (flat at the end) |
| Average win | +$146.82 |
| Average loss | −$40.21 |

## Trades (America/Chicago)

| Opened (CT) | Closed (CT) | Side | Qty | Strike | Entry | Exit | P/L | Exit rule |
|---|---|---|---:|---:|---:|---:|---:|---|
| Thu Dec 3, 8:31 AM | 8:34 AM | put | 1 | 663 | 2.50 | 2.12 | −$38.30 | EMA reverse → calls |
| Thu Dec 3, 8:34 AM | 8:45 AM | call | 2 | 667 | 2.34 | 2.75 | +$81.00 | Supertrend 7×1 TP |
| Fri Dec 4, 8:30 AM | 8:51 AM | put | 2 | 660 | 0.86 | 1.69 | +$165.41 | Supertrend 7×1 TP |
| Tue Dec 9, 8:30 AM | 8:31 AM | put | 1 | 647 | 3.17 | 2.75 | −$42.13 | EMA reverse → calls |
| Tue Dec 9, 8:31 AM | 8:44 AM | call | 2 | 652 | 3.18 | 4.15 | +$194.05 | Supertrend 7×1 TP |

Day P/L: Dec 3 **+$42.70**, Dec 4 **+$165.41**, Dec 9 **+$151.92**. No closed trades on Dec 5, 8, 10, or 11.

Both losers were 1-lot puts stopped by a 200 EMA up-cross within 1–3 minutes, then doubled into calls that Supertrend took profit on. Martingale size went 1 → 2 and finished the week at 2 contracts after the last Supertrend win (size only resets if P/L ≥ $100 **and** `use_take_profit` is on; it is off).

## Caveats

- **Seven sessions is not a sample.** One quiet week of QQQ. Do not treat +$360 as an edge.
- **Marks are a model, not fills.** Constant 20% IV, no bid/ask, no slippage, no commission. Real 0–1 DTE 2-OTM QQQ options move much faster than this BS mid.
- **yfinance 1m** only covers about the last 8 calendar days, RTH only, and drops minutes. This is not SIP.
- **Alpaca was not used** (yfinance succeeded). Paper keys would still be IEX stock bars only; no live, no orders.
- Supertrend never stopped a loser in this run; EMA never took profit. That matches the coded rules, not proof they are profitable.

How to re-run: `.venv/bin/python -m options_bot.backtest --source yfinance --days 7`
