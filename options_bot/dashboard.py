from __future__ import annotations

import json
from collections import defaultdict, deque
import time
from datetime import datetime, time as dtime, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

from options_bot.broker import AlpacaPaperBroker, in_regular_hours
from options_bot.config import BotConfig, load_config
from options_bot.contracts import is_option_symbol, parse_occ
from options_bot.state import load_state


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _norm(value: Any) -> str:
    text = str(value or "").strip().lower()
    if "." in text:
        text = text.split(".")[-1]
    return text


CT = ZoneInfo("America/Chicago")
ET = ZoneInfo("America/New_York")


def _ct_day(value: Any) -> Optional[str]:
    """Calendar day in America/Chicago for a fill timestamp."""
    if value is None:
        return None
    if isinstance(value, datetime):
        stamp = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return stamp.astimezone(CT).date().isoformat()
    text = str(value).strip()
    if not text:
        return None
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(CT).date().isoformat()


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def options_realized_pnl(filled_orders: list[Any], multiplier: int = 100) -> dict[str, Any]:
    """FIFO realized P/L for long option contracts. Premium * 100 * qty."""
    lots: dict[str, deque] = defaultdict(deque)
    realized = 0.0
    closed = 0
    wins = 0
    losses = 0
    by_day: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"realizedPnl": 0.0, "closedTrades": 0, "wins": 0, "losses": 0}
    )
    for order in filled_orders:
        symbol = str(getattr(order, "symbol", "") or "")
        if not is_option_symbol(symbol):
            continue
        side = _norm(getattr(order, "side", ""))
        qty = _to_float(getattr(order, "filled_qty", 0))
        price = _to_float(getattr(order, "filled_avg_price", 0))
        if qty <= 0 or price <= 0:
            continue
        if "buy" in side:
            lots[symbol].append([qty, price])
            continue
        remaining = qty
        trade_pnl = 0.0
        while remaining > 1e-9 and lots[symbol]:
            lot_qty, lot_price = lots[symbol][0]
            matched = min(remaining, lot_qty)
            trade_pnl += (price - lot_price) * matched * multiplier
            lot_qty -= matched
            remaining -= matched
            if lot_qty <= 1e-9:
                lots[symbol].popleft()
            else:
                lots[symbol][0][0] = lot_qty
        if qty > remaining:
            closed += 1
            realized += trade_pnl
            if trade_pnl > 0:
                wins += 1
            elif trade_pnl < 0:
                losses += 1
            day = _ct_day(getattr(order, "filled_at", None))
            if day:
                bucket = by_day[day]
                bucket["realizedPnl"] += trade_pnl
                bucket["closedTrades"] += 1
                if trade_pnl > 0:
                    bucket["wins"] += 1
                elif trade_pnl < 0:
                    bucket["losses"] += 1
    daily = [
        {
            "date": day,
            "realizedPnl": round(row["realizedPnl"], 2),
            "closedTrades": row["closedTrades"],
            "wins": row["wins"],
            "losses": row["losses"],
        }
        for day, row in sorted(by_day.items(), reverse=True)
    ]
    today = datetime.now(CT).date().isoformat()
    today_row = next((row for row in daily if row["date"] == today), None)
    return {
        "realizedPnl": round(realized, 2),
        "closedTrades": closed,
        "wins": wins,
        "losses": losses,
        "dailyPnl": daily,
        "todayRealizedPnl": 0.0 if today_row is None else today_row["realizedPnl"],
        "todayClosedTrades": 0 if today_row is None else today_row["closedTrades"],
        "todayWins": 0 if today_row is None else today_row["wins"],
        "todayLosses": 0 if today_row is None else today_row["losses"],
    }


def _tail_logs(path: Path, limit: int = 40) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
    events: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            events.append({"message": line})
    events.reverse()
    return events


def _parse_reset(stamp: str) -> Optional[datetime]:
    text = str(stamp or "").strip()
    if not text:
        return None
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _order_filled_at(order: Any) -> Optional[datetime]:
    value = getattr(order, "filled_at", None) or getattr(order, "submitted_at", None)
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def orders_after_reset(orders: list[Any], reset_at: str) -> list[Any]:
    """Drop fills from before the scoreboard restart."""
    cutoff = _parse_reset(reset_at)
    if cutoff is None:
        return orders
    kept = []
    for order in orders:
        filled = _order_filled_at(order)
        if filled is None or filled >= cutoff:
            kept.append(order)
    return kept


_chart_cache: dict[str, Any] = {"at": 0.0, "rows": []}


def ema_chart_bars(broker, cfg: BotConfig, *, cache_seconds: float = 20.0) -> list[dict[str, Any]]:
    """Session 1-minute bars, with the 200 and 5 EMAs from the full series.

    The averages use premarket, regular hours, after-hours, and overnight.
    The chart starts at the previous 8:00 PM ET so those bars are visible.
    """
    now = time.time()
    if _chart_cache["rows"] and now - float(_chart_cache["at"]) < cache_seconds:
        return _chart_cache["rows"]
    from datetime import timedelta

    from options_bot.indicators import ema

    try:
        frame = broker.fetch_minute_bars()
    except Exception:
        return _chart_cache["rows"]
    if frame is None or frame.empty:
        return []
    series = ema(frame["close"], cfg.ema_length)
    fast = ema(frame["close"], cfg.ema_exit_length)
    et = ZoneInfo("America/New_York")
    now_et = datetime.now(et)
    start_stamp = datetime.combine(now_et.date(), dtime(20, 0), et) - timedelta(days=1)
    if now_et.weekday() == 0:
        start_stamp -= timedelta(days=2)
    elif now_et.weekday() == 6:
        start_stamp -= timedelta(days=1)
    rows: list[dict[str, Any]] = []
    for ts, bar in frame.iterrows():
        stamp = ts.tz_convert(et)
        if stamp < start_stamp:
            continue
        value = series.loc[ts]
        fast_value = fast.loc[ts]
        rows.append(
            {
                "t": ts.isoformat(),
                "o": round(float(bar["open"]), 4),
                "h": round(float(bar["high"]), 4),
                "l": round(float(bar["low"]), 4),
                "c": round(float(bar["close"]), 4),
                "ema": None if value != value else round(float(value), 4),
                "ema5": None if fast_value != fast_value else round(float(fast_value), 4),
            }
        )
    _chart_cache["at"] = now
    _chart_cache["rows"] = rows
    return rows


def serialize_position(pos: Any) -> dict[str, Any]:
    symbol = str(getattr(pos, "symbol", "") or "")
    occ = parse_occ(symbol)
    qty = _to_float(getattr(pos, "qty", 0))
    return {
        "symbol": symbol,
        "underlying": occ.get("underlying"),
        "optionType": occ.get("option_type"),
        "strike": occ.get("strike"),
        "expiration": occ.get("expiration"),
        "qty": qty,
        "side": _norm(getattr(pos, "side", "")),
        "avgEntryPrice": round(_to_float(getattr(pos, "avg_entry_price", 0)), 4),
        "currentPrice": round(_to_float(getattr(pos, "current_price", 0)), 4),
        "marketValue": round(_to_float(getattr(pos, "market_value", 0)), 2),
        "costBasis": round(_to_float(getattr(pos, "cost_basis", 0)), 2),
        "unrealizedPnl": round(_to_float(getattr(pos, "unrealized_pl", 0)), 2),
        "unrealizedPnlPct": round(_to_float(getattr(pos, "unrealized_plpc", 0)) * 100, 2),
    }


def build_options_snapshot(cfg: Optional[BotConfig] = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    broker = AlpacaPaperBroker(cfg)
    account = broker.trading.get_account()
    clock = broker.clock()
    equity = _to_float(getattr(account, "equity", 0))
    last_equity = _to_float(getattr(account, "last_equity", 0))

    qqq_price = None
    try:
        qqq_price = broker.underlying_price()
    except Exception:
        qqq_price = None

    positions = []
    unrealized = 0.0
    for pos in broker.trading.get_all_positions() or []:
        symbol = str(getattr(pos, "symbol", "") or "")
        asset_class = _norm(getattr(pos, "asset_class", ""))
        if asset_class not in {"us_option", "option"} and not is_option_symbol(symbol):
            continue
        row = serialize_position(pos)
        unrealized += row["unrealizedPnl"]
        positions.append(row)
    positions.sort(key=lambda p: p["unrealizedPnl"], reverse=True)

    from alpaca.trading.requests import GetOrdersRequest

    orders = list(broker.trading.get_orders(filter=GetOrdersRequest(status="all", limit=200)) or [])
    option_orders = [o for o in orders if is_option_symbol(str(getattr(o, "symbol", "") or ""))]
    filled = [
        o
        for o in option_orders
        if _norm(getattr(o, "status", "")) in {"filled", "partially_filled"}
        and _to_float(getattr(o, "filled_qty", 0)) > 0
    ]
    filled_sorted = sorted(
        orders_after_reset(filled, cfg.pnl_reset_at),
        key=lambda o: _order_filled_at(o) or datetime.min.replace(tzinfo=timezone.utc),
    )
    realized = options_realized_pnl(filled_sorted, multiplier=cfg.option_multiplier)

    day_fills = []
    for order in filled_sorted:
        symbol = str(getattr(order, "symbol", "") or "")
        occ = parse_occ(symbol)
        day_fills.append(
            {
                "id": str(getattr(order, "id", "")),
                "symbol": symbol,
                "optionType": occ.get("option_type"),
                "strike": occ.get("strike"),
                "expiration": occ.get("expiration"),
                "side": _norm(getattr(order, "side", "")),
                "qty": _to_float(getattr(order, "filled_qty", 0)),
                "price": round(_to_float(getattr(order, "filled_avg_price", 0)), 4),
                "filledAt": _iso(getattr(order, "filled_at", None)),
            }
        )
    recent = list(reversed(day_fills[-30:]))

    state = load_state(cfg.state_path, starting_size=cfg.starting_contracts)
    bot_pos = state.open_position()
    logs = _tail_logs(Path(cfg.log_path), 40)

    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "paper": True,
        "underlying": cfg.underlying,
        "qqqPrice": qqq_price,
        "clock": {
            "isOpen": bool(getattr(clock, "is_open", False)),
            "regularHours": in_regular_hours(cfg=cfg),
            "timestamp": _iso(getattr(clock, "timestamp", None)),
            "nextOpen": _iso(getattr(clock, "next_open", None)),
            "nextClose": _iso(getattr(clock, "next_close", None)),
        },
        "account": {
            "accountNumber": str(getattr(account, "account_number", "")),
            "status": _norm(getattr(account, "status", "")),
            "cash": round(_to_float(getattr(account, "cash", 0)), 2),
            "equity": round(equity, 2),
            "lastEquity": round(last_equity, 2),
            "buyingPower": round(_to_float(getattr(account, "buying_power", 0)), 2),
            "optionsBuyingPower": round(
                _to_float(getattr(account, "options_buying_power", None) or getattr(account, "buying_power", 0)),
                2,
            ),
        },
        "bot": {
            "size": state.size,
            "profitsSecured": bool(state.profits_secured),
            "haltedAt": state.halted_at,
            "lastBarTs": state.last_bar_ts,
            "takeProfitDollars": cfg.take_profit_dollars,
            "useTakeProfit": bool(cfg.use_take_profit),
            "haltAfterTakeProfit": bool(cfg.halt_after_take_profit),
            "doneForDay": datetime.now(ET).date().isoformat() in {state.profit_stop_date, state.loss_stop_date},
            "startingContracts": cfg.starting_contracts,
            "maxContracts": cfg.max_contracts,
            "firstCrossOnly": bool(cfg.first_cross_only),
            "otmSteps": cfg.otm_steps,
            "callStrikeMode": cfg.call_strike_mode,
            "putStrikeMode": cfg.put_strike_mode,
            "sessionTradeDate": state.session_trade_date,
            "entryWindowEndEt": cfg.entry_window_end_et,
            "requireSupertrendAgree": bool(cfg.require_supertrend_agree_on_entry),
            "emaLength": cfg.ema_length,
            "emaExitLength": cfg.ema_exit_length,
            "premarketHigh": state.premarket_high,
            "premarketLow": state.premarket_low,
            "position": None
            if bot_pos is None
            else {
                "symbol": bot_pos.symbol,
                "optionType": bot_pos.option_type,
                "qty": bot_pos.qty,
                "entryPrice": bot_pos.entry_price,
            },
            "lastTrade": state.last_trade,
        },
        "summary": {
            "openPositions": len(positions),
            "unrealizedPnl": round(unrealized, 2),
            "realizedPnl": realized["realizedPnl"],
            "totalPnl": round(unrealized + realized["realizedPnl"], 2),
            "closedTrades": realized["closedTrades"],
            "wins": realized["wins"],
            "losses": realized["losses"],
            "todayPnl": round(unrealized + realized["todayRealizedPnl"], 2),
            "todayRealizedPnl": realized["todayRealizedPnl"],
            "todayClosedTrades": realized["todayClosedTrades"],
            "todayWins": realized["todayWins"],
            "todayLosses": realized["todayLosses"],
            "dailyPnl": realized["dailyPnl"],
            "pnlResetAt": cfg.pnl_reset_at or None,
        },
        "positions": positions,
        "recentFills": recent,
        "dayFills": day_fills,
        "bars": ema_chart_bars(broker, cfg),
        "signals": logs,
    }
