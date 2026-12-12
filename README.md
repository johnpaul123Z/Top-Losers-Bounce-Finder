# AI Bounce Finder

Rules-based screen for S&P 500 stocks that drop hard while still in an uptrend. It can place paper trades via Alpaca and ships with a backtest.

This repo also includes a **QQQ 1-minute EMA / Supertrend options bot** (`options_bot/`). **Laptop paper trading only** — see [options_bot/README.md](options_bot/README.md). Martingale can blow an account. Live trading is disabled. Do not commit `.env`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env   # fill ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_PAPER=true

.venv/bin/python -m options_bot
# or: ./run_options_bot.sh

# paper-only QQQ 1m options backtest (no orders). See options_bot/BACKTEST.md
.venv/bin/python -m options_bot.backtest --source fixture

# after a $100 take-profit the bot halts; start entries again with:
.venv/bin/python -m options_bot --resume

# optional local UI (Bounce Finder and QQQ Options tabs)
.venv/bin/uvicorn api:app --reload --host 127.0.0.1 --port 8000
# cd ui && npm install && npm run dev  → http://localhost:5173
```

## Security First

- Never commit `.env`.
- Rotate Alpaca keys if they were exposed.
- Keep trading/account data behind backend API authentication.

## Local Run

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run backend API (serves both API and built UI):

```bash
.venv/bin/uvicorn api:app --reload --host 0.0.0.0 --port 8000
```

Run frontend dev server (optional during development):

```bash
cd ui
npm install
VITE_API_BASE_URL=http://localhost:8000 VITE_DASHBOARD_TOKEN=your-token npm run dev
```

Set backend env vars in `.env`:

```env
ALPACA_API_KEY=...
ALPACA_API_SECRET=...
ALPACA_BASE_URL=https://paper-api.alpaca.markets
DASHBOARD_TOKEN=your-token
Dashboard username/password are optional. If set, all routes except /health require Basic Auth.
DASHBOARD_USERNAME=admin
DASHBOARD_PASSWORD=strong-password
ALLOWED_ORIGINS=http://localhost:5173
```

## Trading Script

Manual run:

```bash
.venv/bin/python trade_top_pick.py --notional 5000 --take-profit-pct 8 --stop-loss-pct 15 --require-market-open
```

## Strategy And Backtest

A stock qualifies when its last completed session closed down 5% or more, it is above its 200-day average, it is down 10% or more over 20 sessions, it costs at least $5, and it averages 500,000 shares a day. The deepest 20-session drop is bought at the next open for about $5,000. Exits are set from the fill: +8% take-profit, -15% stop, and a market sell after 15 sessions. Most days nothing qualifies.

```bash
.venv/bin/python backtest.py
```

On 498 current S&P 500 stocks over 10 years, net of a 0.1% cost per trade, the rule won about 65% of trades in both 2016-2022 (548 trades, +1.16% average) and 2023-2026 (679 trades, +1.10% average). Rules were chosen on the earlier years only. 2020 lost money on average, and the worst single trade lost about 28%. The test uses today's index members, which overstates results. Treat it as a paper trial.

## Render Deployment

This repo includes `render.yaml` with:

- `ai-bounce-finder` (single Python service that also serves built UI, including the **QQQ Options** tab)
- `qqq-options-paper-bot` (always-on **worker**; paper QQQ 1m EMA options bot, holds outside RTH)
- `ai-bounce-finder-daily-trade` (weekdays at 14:31 UTC = 9:31 AM ET standard time)
- `ai-bounce-finder-daily-trade-dst` (weekdays at 13:31 UTC = 9:31 AM ET daylight time)

The paper options bot also starts **inside** the existing `ai-bounce-finder` web service when Render sets `RENDER=true` (Git auto-deploy; no extra Blueprint click). Set `OPTIONS_BOT_IN_API=false` on that web service if you later apply the `qqq-options-paper-bot` worker, so you do not run two bots. `ALPACA_PAPER` stays `true`. Live trading is disabled.

Render cron is UTC and cannot follow US daylight saving by itself. Both jobs run every weekday. Each invocation buys only when the market is open and no buy has been placed yet that market day, so the early run is a no-op and the later run places the single ~$5,000 order at the open. It buys only when a stock meets the pullback rule above, and holds up to 15 market days.

On Render, configure secrets:

- `ALPACA_API_KEY`
- `ALPACA_API_SECRET`
- `DASHBOARD_TOKEN`
- `DASHBOARD_USERNAME` (optional)
- `DASHBOARD_PASSWORD` (optional)
- `ALLOWED_ORIGINS`

Cron is already defined in `render.yaml` and runs:

```bash
python trade_top_pick.py --notional 5000 --take-profit-pct 8 --stop-loss-pct 15 --require-market-open
```
