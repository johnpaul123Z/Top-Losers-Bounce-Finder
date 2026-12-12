# QQQ options bot (Alpaca paper only)

1-minute QQQ EMA / Supertrend options bot. **Paper trading only.** Live trading is hard-disabled.

Run it on your laptop, or on Render: the existing `ai-bounce-finder` web service starts the paper bot automatically (`RENDER=true`). Optional worker `qqq-options-paper-bot` is in `render.yaml` if you apply the Blueprint; then set `OPTIONS_BOT_IN_API=false` on the web service so only one bot runs.

## Risk warning

Martingale doubles size after every losing exit (`1 → 2 → 4 → 8 → 16 → 20`). A short losing streak can **blow the paper (or any) account**. The max size cap (default 20) only bounds doubling. Options can expire worthless. This is not investment advice.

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

After a **$100 take-profit** the bot **halts** (no new entries until you resume):

```bash
.venv/bin/python -m options_bot --resume
# or: ./run_options_bot.sh --resume
```

Useful extras: `--paper-check`, `--once`, `--once --dry-run`, `--simulate` (no keys).

Config: `options_bot/config.yaml`. State: `data/options_bot_state.json` (gitignored).

## Strategy rules (implemented literally)

Underlying: **QQQ**. Bars: **1-minute**, regular session only (`09:30–16:00` America/New_York). Indicator: **200 EMA**. Supertrend: ATR period **10**, multiplier **3**.

1. **Call entry.** On a completed 1m close **crossing above** the 200 EMA, buy **1** near-term **nearest ATM** QQQ call. Supertrend is **not** an entry filter unless `require_supertrend_agree_on_entry: true`. Prefer EMA for entries.
2. **Take profit, then stop.** Exit when dollar PnL ≥ **$100**. Reset size to **1**, then **stop trading** until `--resume`. A Supertrend exit that also clears +$100 counts as profits secured.
3. **Losing-call reverse.** If the call is **losing** and the 1m close **crosses down** through the 200 EMA: exit, then buy **2 first-OTM puts**.
4. **Martingale.** Every losing exit doubles next size, capped at 20. Reset to 1 only after a $100 take-profit.
5. **Supertrend exits only:** long calls exit on a bearish flip or 1m low tagging Supertrend lower/support; long puts exit on a bullish flip or 1m high tagging Supertrend high.
6. **One open options position at a time.** Regular hours only. 0DTE skipped after `15:00` ET.

## Optional local React page

Optional. Open the **QQQ Options** tab for paper P/L and live positions. On Render, the same UI is served by `ai-bounce-finder`.

```bash
.venv/bin/uvicorn api:app --reload --host 127.0.0.1 --port 8000
cd ui && npm install && npm run dev
```

Open http://localhost:5173.
