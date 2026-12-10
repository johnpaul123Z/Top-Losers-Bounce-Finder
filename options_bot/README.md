# QQQ options bot (Alpaca paper only)

1-minute QQQ EMA / Supertrend options bot. **Paper trading only.** Live trading is hard-disabled.

## Risk warning

Martingale doubles size after every losing exit (`1 → 2 → 4 → 8`). A short losing streak can consume a large share of buying power and **blow the paper (or any) account**. The max size cap (default 8 contracts) only bounds the doubling; it does not make the strategy safe. Options can expire worthless. This is not investment advice.

## Strategy rules (implemented literally)

Underlying: **QQQ**. Bars: **1-minute**, regular session only (`09:30–16:00` America/New_York). Indicator: **200 EMA**. Supertrend: ATR period **10**, multiplier **3**.

1. **Call entry.** On a completed 1m close **crossing above** the 200 EMA, buy **1** near-term **nearest ATM** QQQ call. Supertrend is **not** an entry filter unless `require_supertrend_agree_on_entry: true` (then Supertrend must also be bullish). Prefer EMA for entries.
2. **Take profit, then stop.** Exit the open options position when dollar PnL ≥ **$100** (`(mark − entry) × 100 × qty`). Reset martingale size to **1**, then **stop trading** — no new entries or EMA reverses until you pass `--resume` or clear `data/options_bot_state.json`. A Supertrend exit that also clears +$100 counts as profits secured.
3. **Losing-call reverse (buy 2 OTM puts).** If the call is **losing** and the 1m close **crosses down** through the 200 EMA: sell/exit the call, then **immediately buy 2 out-of-the-money puts** (first strike strictly below spot, near-term expiry). This is the martingale double (`1 → 2`) and is OTM, not ATM.
4. **Martingale.** Every losing exit (reverse, Supertrend stop, or any close with PnL `< 0`) doubles the next size: `1, 2, 4, …` capped at `max_contracts` (default **8**). Reset to `starting_contracts` (default 1) only after a **$100 take-profit** win. A small winner that is not TP keeps the current size.
5. **Supertrend exits only** (not a second entry, unless both agree on the first call as in rule 1):
   - Long **calls**: exit if Supertrend **flips bearish**, or if the 1m **low tags the Supertrend lower/support** line.
   - Long **puts**: exit if Supertrend **flips bullish**, or if the 1m **high tags the Supertrend high/resistance**.
6. **One open options position at a time.** Puts are not entered from flat; they are only opened on the losing-call EMA reverse (or a later losing-put reverse back into doubled calls).
7. **Regular hours only.** No signals or orders outside the RTH window. 0DTE is skipped after `15:00` ET (QQQ options cutoff is 15:30 ET).

## On your laptop (local only)

No cloud deploy. Three terminals in the repo root, after `python3 -m venv .venv` and `.venv/bin/python -m pip install -r requirements.txt`.

Put paper keys in a gitignored `.env` (copy `.env.example`):

```env
ALPACA_API_KEY=...
ALPACA_SECRET_KEY=...
ALPACA_PAPER=true
ALPACA_BASE_URL=https://paper-api.alpaca.markets
ALLOWED_ORIGINS=http://localhost:5173
```

```bash
# terminal 1 — paper bot (does the trading; regular hours only)
.venv/bin/python -m options_bot

# terminal 2 — API for the dashboard
.venv/bin/uvicorn api:app --reload --host 127.0.0.1 --port 8000

# terminal 3 — React UI
cd ui && npm install && npm run dev
```

Open **http://localhost:5173**. The **QQQ Options** tab polls live paper positions and P/L every 5 seconds. After a $100 take-profit the bot halts; it does not keep trading.

## How to run

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Environment (never commit secrets; do not hardcode keys):

```env
ALPACA_API_KEY=...
ALPACA_SECRET_KEY=...
ALPACA_PAPER=true
```

`ALPACA_API_SECRET` is also accepted (same as the bounce-finder scripts). `ALPACA_PAPER` must be true. The bot always constructs `TradingClient(..., paper=True)` and refuses accounts that do not look like paper.

```bash
# Engine only (no Alpaca keys): synthetic EMA-up cross
.venv/bin/python -m options_bot --simulate

# Unit tests
.venv/bin/python -m pytest tests/ -q

# Connect to Alpaca paper, print account + ATM call / OTM put picks
.venv/bin/python -m options_bot --paper-check

# One completed 1m bar (logs a signal; submits only if RTH is open)
.venv/bin/python -m options_bot --once --dry-run
.venv/bin/python -m options_bot --once

# Live paper loop (polls each 1m close)
.venv/bin/python -m options_bot

# After a $100 take-profit the bot halts. Resume entries:
.venv/bin/python -m options_bot --resume
```

Config: `options_bot/config.yaml` (`ema_length`, Supertrend ATR/multiplier, `take_profit_dollars`, `halt_after_take_profit`, `starting_contracts`, `max_contracts`, `call_strike_mode`, `put_strike_mode`, `otm_steps`).

Logs: JSON lines on stdout and `data/options_bot.log` (gitignored). Every signal, fill, PnL, and size step is logged. State (size + open position) is `data/options_bot_state.json`. The React desk is described under **On your laptop** above.
