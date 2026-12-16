from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from options_bot.config import BotConfig
from options_bot.contracts import pick_strike, strike_mode_for

ET = ZoneInfo("America/New_York")


def minute_history_start(
    now: datetime,
    *,
    ema_length: int = 200,
    bar_lookback_minutes: int = 500,
) -> datetime:
    """Clock time to request so the 200 EMA is warmed up after a weekend.

    A clock-minute lookback before Monday morning lands on Sunday, so the bot
    only has today's bars and will not trade until 202 of them have printed.
    """
    needed = max(int(bar_lookback_minutes), int(ema_length) + 50, 1)
    sessions = max(2, (needed + 389) // 390 + 1)
    # Extra days cover a normal weekend and a Friday holiday.
    calendar_days = sessions + 4
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now - timedelta(days=calendar_days)


class PaperOnlyError(RuntimeError):
    pass


class OptionsApiGap(RuntimeError):
    """Raised when Alpaca options endpoints are missing, unauthorized, or unusable."""


@dataclass
class ContractPick:
    symbol: str
    option_type: str
    strike: float
    expiration: str
    underlying_price: float
    strike_mode: str = "atm"


@dataclass
class OrderFill:
    order_id: str
    symbol: str
    qty: float
    side: str
    filled_avg_price: Optional[float]
    status: str
    raw: Any = None


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def load_paper_credentials() -> tuple[str, str]:
    load_dotenv()
    key = _env("ALPACA_API_KEY")
    secret = _env("ALPACA_SECRET_KEY") or _env("ALPACA_API_SECRET")
    if not key or not secret:
        raise RuntimeError(
            "Missing Alpaca credentials. Set ALPACA_API_KEY and ALPACA_SECRET_KEY "
            "(or ALPACA_API_SECRET) in the environment / .env"
        )
    paper_flag = _env("ALPACA_PAPER", "true").lower()
    if paper_flag in {"0", "false", "no", "live"}:
        raise PaperOnlyError(
            "This bot refuses live trading. Set ALPACA_PAPER=true and use paper keys."
        )
    return key, secret


def _parse_hhmm(value: str) -> dtime:
    hours, minutes = value.split(":", 1)
    return dtime(int(hours), int(minutes))


def in_regular_hours(now: Optional[datetime] = None, cfg: Optional[BotConfig] = None) -> bool:
    cfg = cfg or BotConfig()
    stamp = (now or datetime.now(timezone.utc)).astimezone(ET)
    if stamp.weekday() >= 5:
        return False
    start = _parse_hhmm(cfg.session_start_et)
    end = _parse_hhmm(cfg.session_end_et)
    return start <= stamp.time() < end


def _as_et(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ET)


class AlpacaPaperBroker:
    """Paper-only Alpaca broker. Live trading is hard-disabled."""

    def __init__(self, cfg: BotConfig):
        self.cfg = cfg
        key, secret = load_paper_credentials()
        try:
            from alpaca.trading.client import TradingClient
            from alpaca.data.historical.stock import StockHistoricalDataClient
            from alpaca.data.historical.option import OptionHistoricalDataClient
        except ImportError as exc:
            raise OptionsApiGap("alpaca-py is not installed") from exc

        # paper=True is mandatory. Never pass paper=False.
        self.trading = TradingClient(api_key=key, secret_key=secret, paper=True)
        self.stock_data = StockHistoricalDataClient(api_key=key, secret_key=secret)
        self.option_data = OptionHistoricalDataClient(api_key=key, secret_key=secret)
        self.trading.get_account()

    def clock(self) -> Any:
        return self.trading.get_clock()

    def is_market_open(self) -> bool:
        clock = self.clock()
        return bool(getattr(clock, "is_open", False)) and in_regular_hours(cfg=self.cfg)

    def account_snapshot(self) -> dict[str, Any]:
        account = self.trading.get_account()
        return {
            "account_number": getattr(account, "account_number", None),
            "status": str(getattr(account, "status", "")),
            "buying_power": str(getattr(account, "buying_power", "")),
            "options_buying_power": str(
                getattr(account, "options_buying_power", None)
                or getattr(account, "buying_power", "")
            ),
            "cash": str(getattr(account, "cash", "")),
            "trading_blocked": getattr(account, "trading_blocked", None),
            "paper": True,
        }

    def fetch_minute_bars(self, start: Optional[datetime] = None) -> Any:
        from alpaca.data.enums import DataFeed

        end = datetime.now(timezone.utc)
        if start is None:
            start = minute_history_start(
                end,
                ema_length=self.cfg.ema_length,
                bar_lookback_minutes=self.cfg.bar_lookback_minutes,
            )

        # SIP and BOATS include premarket, after-hours, and overnight, but a
        # request that ends at "now" is rejected on this plan. Pull those
        # through 16 minutes ago, then append the live IEX tail.
        delayed_end = end - timedelta(minutes=16)
        sip = self._fetch_feed(DataFeed.SIP, start, delayed_end)
        boats = self._fetch_feed(DataFeed.BOATS, start, delayed_end)
        iex = self._fetch_feed(DataFeed.IEX, start, end)
        df = merge_session_bars(sip, boats, iex)
        if df.empty:
            raise OptionsApiGap(f"Could not fetch 1-minute bars for {self.cfg.underlying}")
        return _drop_incomplete_bar(clean_isolated_prints(df))

    def _fetch_feed(self, feed, start: datetime, end: datetime):
        import pandas as pd
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame

        try:
            req = StockBarsRequest(
                symbol_or_symbols=self.cfg.underlying,
                timeframe=TimeFrame.Minute,
                start=start,
                end=end,
                feed=feed,
            )
            bars_map = self.stock_data.get_stock_bars(req)
        except Exception:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        if bars_map is None:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        return _bars_to_frame(bars_map, self.cfg.underlying)

    def fetch_rth_minute_bars(self, start: Optional[datetime] = None) -> Any:
        df = self.fetch_minute_bars(start=start)
        return _regular_hours_only(df, self.cfg)

    def underlying_price(self) -> float:
        from alpaca.data.requests import StockLatestTradeRequest

        req = StockLatestTradeRequest(symbol_or_symbols=self.cfg.underlying)
        trades = self.stock_data.get_stock_latest_trade(req)
        trade = trades[self.cfg.underlying]
        return float(trade.price)

    def pick_near_term_contract(self, option_type: str, now: Optional[datetime] = None) -> ContractPick:
        from alpaca.trading.enums import AssetStatus, ContractType
        from alpaca.trading.requests import GetOptionContractsRequest

        option_type = option_type.lower()
        if option_type not in {"call", "put"}:
            raise ValueError("option_type must be call or put")
        price = self.underlying_price()
        now_et = _as_et(now or datetime.now(timezone.utc))
        today = now_et.date()
        cutoff = _parse_hhmm(self.cfg.zero_dte_cutoff_et)
        min_expiry = today
        if now_et.time() >= cutoff:
            min_expiry = today + timedelta(days=1)

        ctype = ContractType.CALL if option_type == "call" else ContractType.PUT
        width = 0.02
        contracts: list[Any] = []
        last_error: Optional[Exception] = None
        for _ in range(3):
            strike_lo = f"{price * (1 - width):.2f}"
            strike_hi = f"{price * (1 + width):.2f}"
            try:
                req = GetOptionContractsRequest(
                    underlying_symbols=[self.cfg.underlying],
                    status=AssetStatus.ACTIVE,
                    expiration_date_gte=min_expiry,
                    expiration_date_lte=today + timedelta(days=self.cfg.max_dte),
                    type=ctype,
                    strike_price_gte=strike_lo,
                    strike_price_lte=strike_hi,
                    limit=1000,
                )
                page = self.trading.get_option_contracts(req)
            except TypeError:
                # Older alpaca-py used underlying_symbol (singular).
                try:
                    req = GetOptionContractsRequest(
                        underlying_symbol=self.cfg.underlying,  # type: ignore[call-arg]
                        status=AssetStatus.ACTIVE,
                        type=ctype,
                        limit=1000,
                    )
                    page = self.trading.get_option_contracts(req)
                except Exception as exc:  # noqa: BLE001
                    raise OptionsApiGap(
                        "Alpaca get_option_contracts failed. Paper options trading may be "
                        f"unavailable or alpaca-py is missing options fields: {exc}"
                    ) from exc
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                width += 0.03
                continue
            contracts = list(getattr(page, "option_contracts", None) or [])
            token = getattr(page, "next_page_token", None)
            while token and len(contracts) < 5000:
                req.page_token = token  # type: ignore[attr-defined]
                page = self.trading.get_option_contracts(req)
                contracts.extend(list(getattr(page, "option_contracts", None) or []))
                token = getattr(page, "next_page_token", None)
            if contracts:
                break
            width += 0.03

        if not contracts:
            raise OptionsApiGap(
                f"No {option_type} contracts for {self.cfg.underlying} near ${price:.2f} "
                f"within {self.cfg.max_dte} DTE. Last error: {last_error}. "
                "Alpaca paper options may not list QQQ contracts for this account."
            )

        tradable = []
        for contract in contracts:
            exp = _contract_expiration(contract)
            if exp is None or exp < min_expiry:
                continue
            tradable.append(contract)
        if not tradable:
            tradable = contracts

        nearest_exp = min(_contract_expiration(c) or date.max for c in tradable)
        same_exp = [c for c in tradable if _contract_expiration(c) == nearest_exp]
        strikes = [float(c.strike_price) for c in same_exp]
        mode = strike_mode_for(option_type, self.cfg.call_strike_mode, self.cfg.put_strike_mode)
        target = pick_strike(
            strikes,
            price,
            option_type,
            mode=mode,
            otm_steps=self.cfg.otm_steps,
        )
        chosen = min(same_exp, key=lambda c: abs(float(c.strike_price) - target))
        return ContractPick(
            symbol=str(chosen.symbol),
            option_type=option_type,
            strike=float(chosen.strike_price),
            expiration=str(nearest_exp),
            underlying_price=price,
            strike_mode=mode,
        )

    def option_mark(self, symbol: str) -> Optional[float]:
        from alpaca.data.requests import OptionLatestQuoteRequest, OptionLatestTradeRequest

        try:
            quotes = self.option_data.get_option_latest_quote(OptionLatestQuoteRequest(symbol_or_symbols=symbol))
            quote = quotes[symbol]
            bid = getattr(quote, "bid_price", None)
            ask = getattr(quote, "ask_price", None)
            if bid and ask and float(bid) > 0 and float(ask) > 0:
                return (float(bid) + float(ask)) / 2.0
            if ask and float(ask) > 0:
                return float(ask)
        except Exception:
            pass
        try:
            trades = self.option_data.get_option_latest_trade(OptionLatestTradeRequest(symbol_or_symbols=symbol))
            trade = trades[symbol]
            if getattr(trade, "price", None):
                return float(trade.price)
        except Exception:
            return None
        return None

    def submit_buy(self, symbol: str, qty: int, *, dry_run: bool = False) -> OrderFill:
        return self._submit(symbol, qty, side="buy", dry_run=dry_run)

    def submit_sell(self, symbol: str, qty: int, *, dry_run: bool = False) -> OrderFill:
        return self._submit(symbol, qty, side="sell", dry_run=dry_run)

    def _submit(self, symbol: str, qty: int, *, side: str, dry_run: bool) -> OrderFill:
        from alpaca.trading.enums import OrderSide, OrderType, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        if qty < 1:
            raise ValueError("qty must be >= 1")
        if dry_run:
            return OrderFill(
                order_id="dry-run",
                symbol=symbol,
                qty=qty,
                side=side,
                filled_avg_price=None,
                status="dry_run",
            )

        kwargs: dict[str, Any] = {
            "symbol": symbol,
            "qty": qty,
            "side": OrderSide.BUY if side == "buy" else OrderSide.SELL,
            "type": OrderType.MARKET,
            "time_in_force": TimeInForce.DAY,
        }
        try:
            from alpaca.trading.enums import PositionIntent

            kwargs["position_intent"] = (
                PositionIntent.BUY_TO_OPEN if side == "buy" else PositionIntent.SELL_TO_CLOSE
            )
        except Exception:
            pass

        order = self.trading.submit_order(MarketOrderRequest(**kwargs))
        return self.wait_for_fill(str(order.id))

    def wait_for_fill(self, order_id: str, timeout_seconds: float = 90.0) -> OrderFill:
        deadline = time.time() + timeout_seconds
        order = None
        while time.time() < deadline:
            order = self.trading.get_order_by_id(order_id)
            status = str(getattr(order, "status", "")).split(".")[-1].lower()
            if status in {"filled", "partially_filled"}:
                price = getattr(order, "filled_avg_price", None)
                return OrderFill(
                    order_id=str(order.id),
                    symbol=str(order.symbol),
                    qty=float(getattr(order, "filled_qty", None) or getattr(order, "qty", 0) or 0),
                    side=str(getattr(order, "side", "")).split(".")[-1].lower(),
                    filled_avg_price=float(price) if price not in (None, "") else None,
                    status=status,
                    raw=order,
                )
            if status in {"canceled", "cancelled", "expired", "rejected", "replaced"}:
                raise OptionsApiGap(f"Order {order_id} ended with status {status}")
            time.sleep(1.0)
        raise OptionsApiGap(f"Timed out waiting for fill on order {order_id}; last={order}")

    def open_option_positions(self) -> list[Any]:
        positions = list(self.trading.get_all_positions() or [])
        out = []
        for pos in positions:
            asset_class = str(getattr(pos, "asset_class", "")).split(".")[-1].lower()
            symbol = str(getattr(pos, "symbol", ""))
            if asset_class in {"us_option", "option"} or _looks_like_option(symbol):
                qty = float(getattr(pos, "qty", 0) or 0)
                if qty:
                    out.append(pos)
        return out

    def close_all_options(self, *, dry_run: bool = False) -> list[OrderFill]:
        fills = []
        for pos in self.open_option_positions():
            qty = int(abs(float(pos.qty)))
            if qty < 1:
                continue
            fills.append(self.submit_sell(str(pos.symbol), qty, dry_run=dry_run))
        return fills


def _looks_like_option(symbol: str) -> bool:
    # OCC: ROOT + YYMMDD + C/P + strike. QQQ example: QQQ241220C00500000
    compact = symbol.replace(" ", "")
    if len(compact) < 15:
        return False
    return any(ch in compact[6:] for ch in ("C", "P"))


def _contract_expiration(contract: Any) -> Optional[date]:
    exp = getattr(contract, "expiration_date", None)
    if exp is None:
        return None
    if isinstance(exp, date) and not isinstance(exp, datetime):
        return exp
    if isinstance(exp, datetime):
        return exp.date()
    return date.fromisoformat(str(exp)[:10])


def _bars_to_frame(bars_map: Any, symbol: str):
    import pandas as pd

    data = bars_map
    if hasattr(bars_map, "df"):
        df = bars_map.df.copy()
    elif hasattr(bars_map, "data"):
        raw = bars_map.data.get(symbol) if isinstance(bars_map.data, dict) else None
        if not raw:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        rows = [
            {
                "timestamp": b.timestamp,
                "open": float(b.open),
                "high": float(b.high),
                "low": float(b.low),
                "close": float(b.close),
                "volume": float(getattr(b, "volume", 0) or 0),
            }
            for b in raw
        ]
        df = pd.DataFrame(rows).set_index("timestamp")
    else:
        df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    if df.empty:
        return df
    if isinstance(df.index, pd.MultiIndex):
        df = df.xs(symbol, level=0)
    df.index = pd.to_datetime(df.index, utc=True)
    df = df.sort_index()
    cols = {c.lower(): c for c in df.columns}
    rename = {}
    for name in ("open", "high", "low", "close", "volume"):
        if name in df.columns:
            continue
        if name in cols:
            rename[cols[name]] = name
    if rename:
        df = df.rename(columns=rename)
    return df[["open", "high", "low", "close", "volume"]]


def merge_session_bars(sip, boats, iex):
    """Overnight and extended bars first, then the live IEX minutes.

    SIP is the consolidated tape (premarket, regular hours, after-hours, and
    most of the overnight session) delayed past 15 minutes. BOATS fills the
    8 PM ET hour SIP often skips. IEX is only the minutes newer than that
    history, so a live bar does not wipe out the extended-hours prices.
    """
    import pandas as pd

    frames = [frame for frame in (sip, boats) if frame is not None and not frame.empty]
    if not frames:
        live = iex if iex is not None else pd.DataFrame()
        return live.sort_index() if not live.empty else live
    merged = pd.concat(frames)
    merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    if iex is not None and not iex.empty:
        tail = iex.loc[iex.index > merged.index.max()]
        if not tail.empty:
            merged = pd.concat([merged, tail]).sort_index()
    return merged


def _regular_hours_only(df, cfg: BotConfig):
    if df.empty:
        return df
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    et = idx.tz_convert(ET)
    start = _parse_hhmm(cfg.session_start_et)
    end = _parse_hhmm(cfg.session_end_et)
    times = et.time
    mask = [(start <= t < end) for t in times]
    out = df.loc[mask].copy()
    out.index = idx[mask]
    return out


def clean_isolated_prints(df, *, max_gap: float = 1.5, max_volume: float = 25000):
    """Drop a thin bar's open or wick when it is far from the surrounding closes.

    A premarket minute can print several dollars off QQQ and then close back at
    the real price. The 200 EMA uses that close, but the chart draws the wick,
    so one bad print makes the average look detached from the market.
    """
    if df is None or getattr(df, "empty", True) or len(df) < 3:
        return df
    import numpy as np

    out = df.copy()
    # Alpaca's frame can hand back read-only arrays. Copy before editing.
    closes = np.array(out["close"], dtype=float, copy=True)
    opens = np.array(out["open"], dtype=float, copy=True)
    highs = np.array(out["high"], dtype=float, copy=True)
    lows = np.array(out["low"], dtype=float, copy=True)
    vols = np.array(out["volume"], dtype=float, copy=True)
    for i in range(len(out)):
        if vols[i] >= max_volume:
            continue
        prev_c = closes[i - 1] if i else closes[i]
        next_c = closes[i + 1] if i + 1 < len(out) else closes[i]
        ref = sorted((prev_c, closes[i], next_c))[1]
        if abs(opens[i] - ref) > max_gap and abs(opens[i] - closes[i]) > max_gap:
            opens[i] = closes[i]
        if lows[i] < ref - max_gap and lows[i] < closes[i] - max_gap:
            lows[i] = min(opens[i], closes[i])
        if highs[i] > ref + max_gap and highs[i] > closes[i] + max_gap:
            highs[i] = max(opens[i], closes[i])
    out["open"] = opens
    out["high"] = highs
    out["low"] = lows
    out["high"] = out[["high", "open", "close"]].max(axis=1)
    out["low"] = out[["low", "open", "close"]].min(axis=1)
    return out


def _drop_incomplete_bar(df):
    if df is None or getattr(df, "empty", True):
        return df
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    last = df.index[-1]
    if last.tzinfo is None:
        last = last.tz_localize("UTC")
    if last.tzinfo is not None:
        last = last.astimezone(timezone.utc)
    if last >= now:
        return df.iloc[:-1]
    return df
