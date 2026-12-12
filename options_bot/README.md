# QQQ options bot (Alpaca paper only)

1-minute QQQ EMA / Supertrend options bot. **Paper trading only.** Live trading is hard-disabled.

Run it on your laptop, or on Render: the existing `ai-bounce-finder` web service starts the paper bot automatically (`RENDER=true`). Optional worker `qqq-options-paper-bot` is in `render.yaml` if you apply the Blueprint; then set `OPTIONS_BOT_IN_API=false` on the web service so only one bot runs.

## Risk warning

Entries are allowed **all regular session** (8:30 CT open through the 3:00 CT close). If a trade is **losing** and EMA crosses the other way, it **sells and reverses** (martingale `1 → 2 → 4 → 8 → 16 → 20`). Size **resets to 1 each trading day**. Open options are **sold at 2:59 PM CT**. Nothing is held overnight. A short losing streak can still **blow the paper (or any) account**. Options can expire worthless. This is not investment advice.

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

## Strategy rules (implemented literally)

Underlying: **QQQ**. Bars: **1-minute**. Indicator: **200 EMA** on regular hours. Supertrend: ATR period **10**, multiplier **1**.

1. **Buy during regular hours.** 8:30 CT open through the close (3:00 CT / 4:00 ET). A 1m close **across the 200 EMA** buys **1** near-term **2-strike OTM** option: **calls** on a cross up, **puts** on a cross down. Supertrend must be on that same side. It does not open a trade by itself. After a flatten, a later cross the same day can enter again.
2. **No premarket level exits.** Premarket high/low are not sell targets or stops.
3. **$100 take-profit.** At **+$100**, sell and put size back to **1**. Keep trading. A winning EMA cross does **not** sell.
4. **Losing reverse.** If the trade is in a **loss** and EMA crosses the other way, sell and buy the opposite side (doubled, still 2-strike OTM). Size also resets to **1** at the next session open.
5. **Supertrend exits.** A Supertrend flip against the position, or price tagging the Supertrend line, flattens the trade (no reverse).
6. **No overnight holds.** Any open option is sold at **15:59 ET / 2:59 CT**. No new entry on that bar.
7. **One open options position at a time.** 0DTE skipped after `15:00` ET.

## Optional local React page

Optional. Open the **QQQ Options** tab for paper P/L and live positions. On Render, the same UI is served by `ai-bounce-finder`.

```bash
.venv/bin/uvicorn api:app --reload --host 127.0.0.1 --port 8000
cd ui && npm install && npm run dev
```

Open http://localhost:5173.
