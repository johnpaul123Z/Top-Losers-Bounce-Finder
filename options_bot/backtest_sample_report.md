# QQQ options paper backtest

- Source: **fixture**
- Underlying: **QQQ** 1-minute RTH
- Bars: 1,170 (2026-12-07 14:30:00+00:00 → 2026-12-09 20:59:00+00:00)
- IV model: 20% Black-Scholes (not live option prints)
- Live trading: **disabled**

## Rules replayed

1. Enter on the first 1m **200 EMA** close-across in 8:30–9:00 CT (9:30–10:00 ET). Calls up, puts down. 2-strike OTM. Supertrend is not an entry filter.
2. **Take profit ONLY** via Supertrend ATR **7 × 1**, and only if the option is **winning**.
3. **Take loss ONLY** via a **200 EMA** opposite cross, and only if the option is **losing** (reverse / martingale).
4. Supertrend never stops a loser. EMA never takes profit. No +$100 take-profit. No premarket stop/target.

## Summary

- Closed trades: **2**
- Wins: **1** (50.0%)
- Supertrend take-profits: **1**
- EMA reverse stops: **1**
- Expiry settlements: **0**
- Realized P/L: **$104.85**
- Open P/L (if still in a trade): **$2,171.11**

## Notes

- source=fixture (synthetic 1m bars; no network)
- Paper rules only. Live trading is not enabled.
- Take profit ONLY via Supertrend 7×1 if winning.
- Take loss ONLY via 200 EMA opposite cross if losing (reverse / martingale).
- Option marks: Black-Scholes IV=20% on 2-strike OTM, $1 grid, Friday expiry.
- still open QQQ261211P00486000 qty=2 mark=13.02 uP/L=$2171.11

## Trades

| opened | closed | side | qty | strike | entry | exit | P/L | action |
|---|---|---|---:|---:|---:|---:|---:|---|
| 2026-12-08 14:31:00+00:00 | 2026-12-08 14:55:00+00:00 | call | 1 | 504.00 | 3.05 | 6.58 | $352.78 | take_profit |
| 2026-12-09 14:31:00+00:00 | 2026-12-09 14:46:00+00:00 | call | 1 | 502.00 | 2.59 | 0.11 | $-247.93 | flip_to_puts |

## Data / API limits

Data / API limits (paper backtest only)
======================================
yfinance
  - 1-minute bars exist only for about the last 8 calendar days.
  - One request: period up to 7d, interval 1m.
  - --days greater than 7 is capped at 7.
  - Regular-hours only in this backtest (prepost=False). Gaps are common.
  - No option prints. Marks are the Black-Scholes model, not Yahoo options.

Alpaca (paper keys, IEX by default)
  - StockHistoricalDataClient only. No orders. Live trading stays off.
  - ALPACA_PAPER must be true (same guard as the bot).
  - IEX 1m is not SIP: bars can differ from the tape the bot sees live.
  - About 10,000 bars per request (~25 RTH days). This loader chunks by 15 calendar days.
  - Free / paper accounts often cannot use the SIP feed (403).
  - Rate limit is typically ~200 requests/minute.
  - Historical option quotes are not used here.

CSV
  - Columns: timestamp, open, high, low, close (volume optional).
  - Timestamps should be timezone-aware; naive stamps are treated as UTC.

Model (all sources)
  - 2-strike OTM on a $1 QQQ grid, Friday expiry, skip 0DTE after 15:00 ET.
  - Black-Scholes mid, default IV 20%, $0.01 floor, no slippage, no commission.
  - Still-open contracts settle to intrinsic on the 15:59 ET bar of expiry.

