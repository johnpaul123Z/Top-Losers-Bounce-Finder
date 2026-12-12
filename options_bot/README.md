# QQQ options bot (Alpaca paper only)

1-minute QQQ EMA / Supertrend options bot. **Paper trading only.** Live trading is hard-disabled.

Run it on your laptop, or on Render: the existing `ai-bounce-finder` web service starts the paper bot automatically (`RENDER=true`). Optional worker `qqq-options-paper-bot` is in `render.yaml` if you apply the Blueprint; then set `OPTIONS_BOT_IN_API=false` on the web service so only one bot runs.

## Risk warning

Default is **one new entry per session** at the 8:30 CT open (first 1-minute close across the 200 EMA). It will not chase later fresh entries. If that trade is **losing** and EMA crosses the other way, it **sells and reverses** (martingale `1 → 2 → 4 → 8 → 16 → 20`). A short losing streak can **blow the paper (or any) account**. Options can expire worthless. This is not investment advice.

## Run on your laptop

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` (never commit it):

```env
ALPACA_API_KEY=...
ALPACA_SECRET_KEY=...
ALPACA_PAPER=true
ALPACA_BASE_URL=https://paper-api.alpaca.markets
```

`ALPACA_API_SECRET` is also accepted. `ALPACA_PAPER` must be true. The bot always uses `TradingClient(..., paper=True)`.

```bash
# paper loop (regular hours only; logs JSON to stdout and data/options_bot.log)
.venv/bin/python -m options_bot

# same thing:
./run_options_bot.sh
```

`--resume` clears a halt if you turn take-profit back on. Useful extras: `--paper-check`, `--once`, `--once --dry-run`, `--simulate` (no keys).

Config: `options_bot/config.yaml`. State: `data/options_bot_state.json` (gitignored).

## Backtest (paper rules, no orders)

Historical 1-minute QQQ replay. Live trading stays off. See [BACKTEST.md](BACKTEST.md) for data/API limits and [backtest_sample_report.md](backtest_sample_report.md) for a sample.

```bash
.venv/bin/python -m options_bot.backtest --source fixture
.venv/bin/python -m options_bot.backtest --source yfinance --days 7
.venv/bin/python -m options_bot.backtest --source alpaca --days 20
```

## Strategy rules (implemented literally)

Underlying: **QQQ**. Bars: **1-minute**. Indicator: **200 EMA** on regular hours. Supertrend: ATR period **7**, multiplier **1** (not 10/3). **Paper only.**

1. **Buy at the open.** 8:30–9:00 CT (9:30–10:00 ET). The first 1m close **across the 200 EMA** buys **1** near-term **2-strike OTM** option: **calls** on a cross up, **puts** on a cross down. Supertrend is **not** used to enter. Later *new* entries that day are ignored.
2. **Take profit ONLY via Supertrend 7×1, and only if the option is winning.** Long **calls** take profit on a **bearish Supertrend flip** or when the 1m **low tags Supertrend lower/support**. Long **puts** take profit on a **bullish Supertrend flip** or when the 1m **high tags Supertrend high/resistance**. Supertrend **never** stops a loser.
3. **Take loss ONLY via a 200 EMA opposite crossover, and only if the option is losing.** Sell the loser and reverse into the opposite 2-strike OTM side (martingale double). EMA **never** takes profit.
4. **No other exits.** No standalone +$100 take-profit. Premarket high/low does **not** take profit or stop.
5. **One open options position at a time.** 0DTE skipped after `15:00` ET.

## Optional local React page

Optional. Open the **QQQ Options** tab for paper P/L and live positions. On Render, the same UI is served by `ai-bounce-finder`.

```bash
.venv/bin/uvicorn api:app --reload --host 127.0.0.1 --port 8000
cd ui && npm install && npm run dev
```

Open http://localhost:5173.
