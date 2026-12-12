# QQQ options paper backtest

Replays the **current paper rules** on historical **1-minute QQQ** bars. It does **not** place orders and does **not** enable live trading. Option P/L is a Black-Scholes mark (2-strike OTM, Friday expiry), not historical option prints.

## How to run

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

```bash
# no keys, no network — synthetic 1m bars + sample-shaped report
.venv/bin/python -m options_bot.backtest --source fixture

# last ~7 days of Yahoo 1-minute QQQ (no Alpaca keys)
.venv/bin/python -m options_bot.backtest --source yfinance --days 7

# longer 1m history via Alpaca paper keys (IEX stock bars only; no orders)
.venv/bin/python -m options_bot.backtest --source alpaca --days 20

# your own bars
.venv/bin/python -m options_bot.backtest --source csv --csv qqq_1m.csv

# write a report
.venv/bin/python -m options_bot.backtest --source fixture --report data/qqq_options_backtest.md
```

Print data/API limits only:

```bash
.venv/bin/python -m options_bot.backtest --limits
```

Sample report (from `--source fixture`): [`backtest_sample_report.md`](backtest_sample_report.md).

Ran yfinance 7d result (paper, Dec 3–11 2026): [`backtest_yfinance_7d_report.md`](backtest_yfinance_7d_report.md).

`ALPACA_PAPER` must stay `true`. The Alpaca path uses `StockHistoricalDataClient` only. `TradingClient` is not constructed. Live trading stays off.

## Rules replayed

1. **Enter** on the first 1m **200 EMA** close-across in 8:30–9:00 CT (9:30–10:00 ET). Calls on a cross up, puts on a cross down. 2-strike OTM. Supertrend is not an entry filter.
2. **Take profit ONLY** via Supertrend ATR **7 × 1**, and only if the option is **winning**.
3. **Take loss ONLY** via a **200 EMA** opposite cross, and only if the option is **losing** (reverse / martingale).
4. Supertrend never stops a loser. EMA never takes profit. No +$100 take-profit. No premarket stop/target.

## Data / API limits

**yfinance**

- 1-minute bars exist only for about the last **8 calendar days**.
- One request: `period` up to **7d**, `interval=1m`. `--days` above 7 is capped at 7.
- This backtest uses regular hours only (`prepost=False`). Minute gaps are common.
- No option prints.

**Alpaca (paper keys)**

- IEX 1-minute **stock** bars. Not SIP. Can differ from the tape the live paper bot sees.
- About **10,000 bars per request** (~25 RTH days). The loader chunks 15 calendar days at a time.
- Paper / free accounts often cannot use SIP (403).
- Typical rate limit ~**200 requests/minute**.
- Historical option quotes are **not** used.

**Model (every source)**

- $1 QQQ strike grid, 2-strike OTM, Friday expiry, skip 0DTE after 15:00 ET.
- Black-Scholes mid, default **IV 20%** (`--iv 0.20`), $0.01 floor.
- No slippage, no commission.
- Contracts still open at 15:59 ET on expiry settle to **intrinsic**.
