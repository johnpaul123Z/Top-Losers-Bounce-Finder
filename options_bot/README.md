# QQQ options bot (Alpaca paper only)

1-minute QQQ EMA / Supertrend options bot. **Paper trading only.** Live trading is hard-disabled.

Run it on your laptop, or on Render: the existing `ai-bounce-finder` web service starts the paper bot automatically (`RENDER=true`). Optional worker `qqq-options-paper-bot` is in `render.yaml` if you apply the Blueprint; then set `OPTIONS_BOT_IN_API=false` on the web service so only one bot runs.

## Risk warning

Entries are allowed **all regular session** (8:30 CT open through the 3:00 CT close) until the day's realized P/L is positive. A losing streak grows the next buy by **1.25x**, rounded up to a whole contract, with **no cap**: **1, 2, 3, 4, 5, 7, 9, 12, 15, 19, ...**. Size **resets to 1 each trading day**. Open options are **sold at 2:59 PM CT**. Nothing is held overnight. An uncapped losing streak can **blow the paper (or any) account**. Options can expire worthless. This is not investment advice.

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

Underlying: **QQQ**. Bars: **1-minute**, including premarket, overnight, and after-hours so the averages match a continuous chart. **200 EMA** is the buy line. **5 EMA** is the sell line.

1. **Buy during regular hours.** 8:30 CT open through the close (3:00 CT / 4:00 ET). A 1m close **across the 200 EMA** buys a near-term **2-strike OTM** option: **calls** on a cross up, **puts** on a cross down. The bot also buys **bounces**, **rejections**, and **breakthroughs** on the 200 EMA when the **next candle opens** on the confirming side: open **above** after a bounce or up-break buys calls; open **below** after a rejection or down-break buys puts.
2. **Sell on the 5 EMA.** A 1m close **across the 5 EMA** against the open option sells it, win or loss. If that same bar also closes through the 200 EMA and the exit is a loss, it buys the other side.
3. **Done when the day is green.** New trades stop once that session's realized P/L is positive. A single winning exit does not stop the day while the session is still red. The next session starts again at 1 contract. A losing exit, including a flip to the other side, grows size by 1.25x, rounded up, with no size cap. `max_contracts: 0` means no ceiling. A positive `max_contracts` still ends the day after a losing exit at that size (`stop_after_max_loss`).
4. **No overnight holds.** Any open option is sold at **15:59 ET / 2:59 CT**. No new entry on that bar.
5. **One open options position at a time.** 0DTE skipped after `15:00` ET.

## Optional local React page

Optional. Open the **QQQ Options** tab for paper P/L and live positions. On Render, the same UI is served by `ai-bounce-finder`.

```bash
.venv/bin/uvicorn api:app --reload --host 127.0.0.1 --port 8000
cd ui && npm install && npm run dev
```

Open http://localhost:5173.
