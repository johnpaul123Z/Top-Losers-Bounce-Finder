"""Replay the paper QQQ options rules on historical 1-minute bars.

Never places orders. Never enables live trading. Option marks are a
Black-Scholes model (see option_model.py), not historical option prints.

Run:
  .venv/bin/python -m options_bot.backtest --source fixture
  .venv/bin/python -m options_bot.backtest --source yfinance --days 7
  .venv/bin/python -m options_bot.backtest --source alpaca --days 20
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from options_bot.broker import PaperOnlyError, _regular_hours_only, load_paper_credentials
from options_bot.config import BotConfig, load_config
from options_bot.indicators import add_indicators
from options_bot.levels import et_stamp, in_entry_window
from options_bot.option_model import (
    occ_symbol,
    option_mark,
    otm_strike,
    pick_expiration,
    settle_intrinsic,
)
from options_bot.signals import had_prior_session_ema_cross
from options_bot.sizing import size_after_pnl
from options_bot.strategy import OpenPosition, evaluate, position_pnl

ET = "America/New_York"
YFINANCE_MAX_DAYS_1M = 7
ALPACA_CHUNK_CALENDAR_DAYS = 15
ALPACA_BARS_PER_REQUEST = 10_000

DATA_LIMITS = """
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
""".strip()


@dataclass
class BacktestTrade:
    opened_at: str
    closed_at: str
    option_type: str
    symbol: str
    qty: int
    strike: float
    expiration: str
    entry: float
    exit: float
    pnl: float
    reason: str
    action: str


@dataclass
class BacktestResult:
    source: str
    underlying: str
    bar_count: int
    start: Optional[str]
    end: Optional[str]
    iv: float
    trades: list[BacktestTrade] = field(default_factory=list)
    open_pnl: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def realized_pnl(self) -> float:
        return float(sum(t.pnl for t in self.trades))

    @property
    def take_profits(self) -> int:
        return sum(1 for t in self.trades if t.action == "take_profit")

    @property
    def ema_stops(self) -> int:
        return sum(1 for t in self.trades if t.action in {"flip_to_puts", "flip_to_calls"})

    @property
    def expiries(self) -> int:
        return sum(1 for t in self.trades if t.action == "expiry")

    @property
    def wins(self) -> int:
        return sum(1 for t in self.trades if t.pnl > 0)


def _opt_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _session_date(ts) -> str:
    return et_stamp(ts).date().isoformat()


def _normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [str(col[0]).lower() for col in out.columns]
    else:
        out.columns = [str(col).lower() for col in out.columns]
    rename = {}
    for name in ("open", "high", "low", "close", "volume"):
        if name in out.columns:
            continue
        if name == "close" and "adj close" in out.columns:
            rename["adj close"] = "close"
    if rename:
        out = out.rename(columns=rename)
    for col in ("open", "high", "low", "close"):
        if col not in out.columns:
            raise ValueError(f"Bars are missing column {col}")
    if "volume" not in out.columns:
        out["volume"] = 0.0
    out.index = pd.to_datetime(out.index, utc=True)
    return out.sort_index()[["open", "high", "low", "close", "volume"]].astype(float)


def rth_minute_index(day: date) -> pd.DatetimeIndex:
    start = pd.Timestamp(datetime.combine(day, time(9, 30)), tz=ET)
    end = pd.Timestamp(datetime.combine(day, time(15, 59)), tz=ET)
    return pd.date_range(start, end, freq="min", tz=ET)


def _ohlc_from_close(close: float, width: float = 0.15) -> dict[str, float]:
    c = float(close)
    w = abs(float(width))
    return {"open": c, "high": c + w, "low": c - w, "close": c, "volume": 1_000_000.0}


def fixture_bars() -> pd.DataFrame:
    """Deterministic 1m QQQ-like bars: warmup, EMA-up entry, Supertrend take-profit.

    Then a losing call that Supertrend does not stop, then a 200 EMA reverse.
    """
    warmup_day = date(2026, 12, 7)  # Monday
    trade_day = date(2026, 12, 8)  # Tuesday
    loss_day = date(2026, 12, 9)  # Wednesday
    rows: list[tuple[pd.Timestamp, dict[str, float]]] = []

    for ts in rth_minute_index(warmup_day):
        rows.append((ts, _ohlc_from_close(500.0, 0.12)))

    trade_idx = rth_minute_index(trade_day)
    px = 500.0
    for i, ts in enumerate(trade_idx):
        if i == 0:
            px = 500.0
        elif i == 1:
            px = 502.4  # first 09:31 ET close across the 200 EMA
        elif i < 25:
            px = 502.4 + (i - 1) * 0.35  # grind up; call should be winning
        elif i < 40:
            px = px - 1.8  # dump hard so Supertrend 7×1 flips while still winning
        else:
            px = 490.0  # park below the 200 EMA so Wednesday can cross up
        rows.append((ts, _ohlc_from_close(px, 0.25 if i < 25 else 1.2)))

    loss_idx = rth_minute_index(loss_day)
    px = 490.0
    for i, ts in enumerate(loss_idx):
        if i == 0:
            px = 490.0  # still below EMA after Tuesday's park
        elif i == 1:
            px = 500.8  # 09:31 ET close across the 200 EMA → call
        elif i < 16:
            px = 500.8 - (i - 1) * 0.45  # loser; Supertrend may flip — must not stop
        elif i == 16:
            px = 488.0  # close down through EMA while losing → reverse
        else:
            px = min(px, 488.0) - 0.04
        width = 0.35 if i < 2 else 1.1
        rows.append((ts, _ohlc_from_close(px, width)))

    frame = pd.DataFrame([r[1] for r in rows], index=pd.DatetimeIndex([r[0] for r in rows], tz=ET))
    return _normalize_ohlcv(frame)


def cap_yfinance_days(days: int) -> int:
    return min(max(1, int(days)), YFINANCE_MAX_DAYS_1M)


def load_yfinance_minutes(symbol: str, days: int) -> pd.DataFrame:
    import yfinance as yf

    capped = cap_yfinance_days(days)
    raw = yf.download(
        symbol,
        period=f"{capped}d",
        interval="1m",
        auto_adjust=True,
        progress=False,
        prepost=False,
        threads=False,
    )
    if raw is None or raw.empty:
        raise RuntimeError(
            f"yfinance returned no 1m bars for {symbol}. "
            "Yahoo only keeps about 7 days of 1-minute data."
        )
    return _normalize_ohlcv(raw)


def load_csv_minutes(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    if "timestamp" in df.columns:
        df = df.set_index("timestamp")
    elif "Datetime" in df.columns:
        df = df.set_index("Datetime")
    return _normalize_ohlcv(df)


def load_alpaca_minutes(symbol: str, days: int, cfg: BotConfig) -> pd.DataFrame:
    """IEX 1m history via paper credentials. No TradingClient, no orders."""
    from datetime import timezone

    from alpaca.data.enums import DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame
    from options_bot.broker import _bars_to_frame

    key, secret = load_paper_credentials()
    client = StockHistoricalDataClient(api_key=key, secret_key=secret)
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=max(1, int(days)))
    frames: list[pd.DataFrame] = []
    cursor = start
    last_error: Optional[Exception] = None
    while cursor < end:
        chunk_end = min(cursor + timedelta(days=ALPACA_CHUNK_CALENDAR_DAYS), end)
        bars_map = None
        for feed in (DataFeed.IEX,):
            try:
                req = StockBarsRequest(
                    symbol_or_symbols=symbol,
                    timeframe=TimeFrame.Minute,
                    start=cursor,
                    end=chunk_end,
                    feed=feed,
                )
                bars_map = client.get_stock_bars(req)
                break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        if bars_map is None:
            raise RuntimeError(f"Alpaca 1m bars failed: {last_error}")
        piece = _bars_to_frame(bars_map, symbol)
        if piece is not None and not piece.empty:
            frames.append(piece)
        cursor = chunk_end
    if not frames:
        raise RuntimeError("Alpaca returned no 1-minute bars")
    df = _normalize_ohlcv(pd.concat(frames).sort_index())
    df = df[~df.index.duplicated(keep="last")]
    return _regular_hours_only(df, cfg)


def load_bars(source: str, cfg: BotConfig, *, days: int = 7, csv: Optional[str] = None) -> tuple[pd.DataFrame, list[str]]:
    notes: list[str] = []
    source = (source or "yfinance").lower()
    if source == "fixture":
        return fixture_bars(), ["source=fixture (synthetic 1m bars; no network)"]
    if source == "csv":
        if not csv:
            raise ValueError("--csv path is required with --source csv")
        return load_csv_minutes(csv), [f"source=csv {csv}"]
    if source == "yfinance":
        capped = cap_yfinance_days(days)
        if days > YFINANCE_MAX_DAYS_1M:
            notes.append(
                f"yfinance 1m only keeps ~{YFINANCE_MAX_DAYS_1M} days; capped --days {days} → {capped}"
            )
        bars = load_yfinance_minutes(cfg.underlying, days)
        bars = _regular_hours_only(bars, cfg)
        notes.append(
            f"source=yfinance 1m period={capped}d (Yahoo 1m limit ~{YFINANCE_MAX_DAYS_1M} days)"
        )
        return bars, notes
    if source == "alpaca":
        bars = load_alpaca_minutes(cfg.underlying, days, cfg)
        notes.append(f"source=alpaca IEX 1m days={days} (paper keys, no orders)")
        return bars, notes
    raise ValueError("source must be fixture, yfinance, alpaca, or csv")


def _open_contract(cfg: BotConfig, option_type: str, qty: int, spot: float, now_et: datetime, iv: float) -> tuple[OpenPosition, dict[str, Any]]:
    expiry = pick_expiration(
        now_et,
        zero_dte_cutoff_et=cfg.zero_dte_cutoff_et,
        max_dte=cfg.max_dte,
    )
    strike = otm_strike(spot, option_type, otm_steps=cfg.otm_steps)
    entry = option_mark(spot, option_type, strike=strike, now_et=now_et, expiration=expiry, iv=iv)
    symbol = occ_symbol(cfg.underlying, expiry, option_type, strike)
    pos = OpenPosition(option_type=option_type, qty=int(qty), entry_price=entry, symbol=symbol)
    meta = {"strike": strike, "expiration": expiry, "spot": spot}
    return pos, meta


def replay(bars: pd.DataFrame, cfg: BotConfig, *, source: str = "bars", iv: float = 0.20) -> BacktestResult:
    notes = [
        "Paper rules only. Live trading is not enabled.",
        "Take profit ONLY via Supertrend 7×1 if winning.",
        "Take loss ONLY via 200 EMA opposite cross if losing (reverse / martingale).",
        f"Option marks: Black-Scholes IV={iv:.0%} on 2-strike OTM, $1 grid, Friday expiry.",
    ]
    if bars is None or bars.empty:
        return BacktestResult(
            source=source,
            underlying=cfg.underlying,
            bar_count=0,
            start=None,
            end=None,
            iv=iv,
            notes=notes + ["no bars"],
        )

    rth = _regular_hours_only(_normalize_ohlcv(bars), cfg)
    frame = add_indicators(
        rth,
        ema_length=cfg.ema_length,
        atr_period=cfg.supertrend_atr_period,
        multiplier=cfg.supertrend_multiplier,
    )
    result = BacktestResult(
        source=source,
        underlying=cfg.underlying,
        bar_count=len(frame),
        start=str(frame.index[0]) if len(frame) else None,
        end=str(frame.index[-1]) if len(frame) else None,
        iv=iv,
        notes=notes,
    )

    size = cfg.starting_contracts
    position: Optional[OpenPosition] = None
    meta: dict[str, Any] = {}
    opened_at: Optional[str] = None
    session_trade_date: Optional[str] = None
    trades: list[BacktestTrade] = []

    def close_now(ts_str: str, mark: float, action: str, reason: str) -> float:
        nonlocal position, size
        assert position is not None
        pnl = position_pnl(position, mark, cfg.option_multiplier)
        trades.append(
            BacktestTrade(
                opened_at=opened_at or ts_str,
                closed_at=ts_str,
                option_type=position.option_type,
                symbol=position.symbol,
                qty=position.qty,
                strike=float(meta.get("strike") or 0.0),
                expiration=str(meta.get("expiration") or ""),
                entry=position.entry_price,
                exit=float(mark),
                pnl=float(pnl),
                reason=reason,
                action=action,
            )
        )
        if action != "expiry":
            size = size_after_pnl(
                size,
                pnl,
                take_profit_dollars=cfg.take_profit_dollars,
                starting_contracts=cfg.starting_contracts,
                max_contracts=cfg.max_contracts,
            )
            if action == "take_profit" and cfg.use_take_profit:
                size = cfg.starting_contracts
        size = cfg.clamp_qty(size)
        position = None
        return pnl

    for i in range(1, len(frame)):
        last = frame.iloc[i]
        prev = frame.iloc[i - 1]
        ts = frame.index[i]
        now_et = et_stamp(ts)
        session = _session_date(ts)
        window = in_entry_window(ts, cfg.session_start_et, cfg.entry_window_end_et)
        spot = float(last["close"])

        if position is not None:
            expiry: date = meta["expiration"]
            last_rth = now_et.time() >= time(15, 59)
            if expiry < now_et.date() or (expiry == now_et.date() and last_rth):
                mark = settle_intrinsic(spot, position.option_type, float(meta["strike"]))
                close_now(str(ts), mark, "expiry", "expired; settled to intrinsic at the RTH close")
                continue

        mark = None
        if position is not None:
            mark = option_mark(
                spot,
                position.option_type,
                strike=float(meta["strike"]),
                now_et=now_et,
                expiration=meta["expiration"],
                iv=iv,
            )

        already_used = bool(
            cfg.first_cross_only
            and (
                session_trade_date == session
                or had_prior_session_ema_cross(
                    frame.iloc[: i + 1],
                    session_start_et=cfg.session_start_et,
                    require_supertrend_agree=cfg.require_supertrend_agree_on_entry,
                )
            )
        )
        decision = evaluate(
            prev_close=float(prev["close"]),
            close=spot,
            prev_ema=float(prev["ema"]),
            ema=float(last["ema"]),
            low=float(last["low"]),
            high=float(last["high"]),
            st_direction=_opt_float(last.get("direction")),
            prev_st_direction=_opt_float(prev.get("direction")),
            st_lower=_opt_float(last.get("lower")),
            st_upper=_opt_float(last.get("upper")),
            position=position,
            mark=mark,
            size=size,
            cfg=cfg,
            allow_exits=True,
            profits_secured=False,
            allow_new_entry=not already_used,
            in_entry_window=window,
        )

        if decision.action in {"enter_call", "enter_put"}:
            option_type = "call" if decision.action == "enter_call" else "put"
            position, meta = _open_contract(cfg, option_type, decision.qty, spot, now_et, iv)
            opened_at = str(ts)
            session_trade_date = session
            size = cfg.clamp_qty(decision.qty)
            continue

        if decision.action == "take_profit" and position is not None and mark is not None:
            close_now(str(ts), mark, "take_profit", decision.reason)
            continue

        if decision.action in {"flip_to_puts", "flip_to_calls"} and position is not None and mark is not None:
            close_now(str(ts), mark, decision.action, decision.reason)
            option_type = "put" if decision.action == "flip_to_puts" else "call"
            position, meta = _open_contract(cfg, option_type, decision.qty, spot, now_et, iv)
            opened_at = str(ts)
            session_trade_date = session
            size = cfg.clamp_qty(decision.qty)
            continue

    if position is not None:
        last = frame.iloc[-1]
        now_et = et_stamp(frame.index[-1])
        mark = option_mark(
            float(last["close"]),
            position.option_type,
            strike=float(meta["strike"]),
            now_et=now_et,
            expiration=meta["expiration"],
            iv=iv,
        )
        result.open_pnl = position_pnl(position, mark, cfg.option_multiplier)
        result.notes.append(
            f"still open {position.symbol} qty={position.qty} mark={mark:.2f} uP/L=${result.open_pnl:.2f}"
        )

    result.trades = trades
    return result


def format_report(result: BacktestResult) -> str:
    wins = result.wins
    n = len(result.trades)
    win_pct = (100.0 * wins / n) if n else 0.0
    lines = [
        "# QQQ options paper backtest",
        "",
        f"- Source: **{result.source}**",
        f"- Underlying: **{result.underlying}** 1-minute RTH",
        f"- Bars: {result.bar_count:,} ({result.start} → {result.end})",
        f"- IV model: {result.iv:.0%} Black-Scholes (not live option prints)",
        "- Live trading: **disabled**",
        "",
        "## Rules replayed",
        "",
        "1. Enter on the first 1m **200 EMA** close-across in 8:30–9:00 CT (9:30–10:00 ET). Calls up, puts down. 2-strike OTM. Supertrend is not an entry filter.",
        "2. **Take profit ONLY** via Supertrend ATR **7 × 1**, and only if the option is **winning**.",
        "3. **Take loss ONLY** via a **200 EMA** opposite cross, and only if the option is **losing** (reverse / martingale).",
        "4. Supertrend never stops a loser. EMA never takes profit. No +$100 take-profit. No premarket stop/target.",
        "",
        "## Summary",
        "",
        f"- Closed trades: **{n}**",
        f"- Wins: **{wins}** ({win_pct:.1f}%)",
        f"- Supertrend take-profits: **{result.take_profits}**",
        f"- EMA reverse stops: **{result.ema_stops}**",
        f"- Expiry settlements: **{result.expiries}**",
        f"- Realized P/L: **${result.realized_pnl:,.2f}**",
        f"- Open P/L (if still in a trade): **${result.open_pnl:,.2f}**",
        "",
        "## Notes",
        "",
    ]
    for note in result.notes:
        lines.append(f"- {note}")
    lines.extend(["", "## Trades", ""])
    if not result.trades:
        lines.append("_No closed trades._")
    else:
        lines.append("| opened | closed | side | qty | strike | entry | exit | P/L | action |")
        lines.append("|---|---|---|---:|---:|---:|---:|---:|---|")
        for t in result.trades:
            lines.append(
                f"| {t.opened_at} | {t.closed_at} | {t.option_type} | {t.qty} | {t.strike:.2f} | "
                f"{t.entry:.2f} | {t.exit:.2f} | ${t.pnl:.2f} | {t.action} |"
            )
    lines.extend(["", "## Data / API limits", "", DATA_LIMITS, ""])
    return "\n".join(lines) + "\n"


def result_json(result: BacktestResult) -> dict[str, Any]:
    payload = asdict(result)
    payload["realized_pnl"] = result.realized_pnl
    payload["take_profits"] = result.take_profits
    payload["ema_stops"] = result.ema_stops
    payload["expiries"] = result.expiries
    payload["wins"] = result.wins
    return payload


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Paper-only QQQ 1m options backtest (no live trading, no orders)"
    )
    parser.add_argument("--source", choices=("fixture", "yfinance", "alpaca", "csv"), default="fixture")
    parser.add_argument("--days", type=int, default=7, help="Lookback days (yfinance capped at 7; alpaca chunks)")
    parser.add_argument("--csv", default=None, help="CSV path when --source csv")
    parser.add_argument("--iv", type=float, default=0.20, help="Black-Scholes IV used to mark 2-OTM options")
    parser.add_argument("--report", default=None, help="Write markdown report to this path (also prints)")
    parser.add_argument("--json", dest="json_path", default=None, help="Write JSON result to this path")
    parser.add_argument("--limits", action="store_true", help="Print data/API limits and exit")
    args = parser.parse_args(argv)

    if args.limits:
        print(DATA_LIMITS)
        return 0

    cfg = load_config()
    try:
        bars, load_notes = load_bars(args.source, cfg, days=args.days, csv=args.csv)
    except PaperOnlyError as exc:
        print(f"refusing live credentials: {exc}")
        return 2
    result = replay(bars, cfg, source=args.source, iv=args.iv)
    result.notes = load_notes + result.notes
    report = format_report(result)
    print(report)
    if args.report:
        path = Path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report, encoding="utf-8")
        print(f"wrote {path}")
    if args.json_path:
        path = Path(args.json_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result_json(result), indent=2, default=str) + "\n", encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
