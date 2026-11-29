"""
Backtest of the live rule on 10 years of daily bars for the S&P 500 universe.

Run: python backtest.py
Entry is the open after the signal day. Exits are gap-aware. Stop wins a same-day tie.
Rules were picked on 2016-2022. 2023-2026 was not used to choose them.
"""
import numpy as np
import pandas as pd
import yfinance as yf

from main import (
    DROP_THRESHOLD,
    HOLD_DAYS,
    MIN_AVG_VOLUME,
    MIN_PRICE,
    PULLBACK_20D,
    STOP_LOSS_PCT,
    TAKE_PROFIT_PCT,
    load_universe,
)

COST = 0.001
SPLIT = pd.Timestamp("2023-01-01")


def _shift(values, k):
    out = np.full(len(values), np.nan)
    if k < len(values):
        out[: len(values) - k] = values[k:]
    return out


def simulate(frame, tp, sl, hold):
    """Net return of buying the next open after each bar. One ticker, every bar, sorted by date."""
    o = frame.Open.to_numpy(float)
    h = frame.High.to_numpy(float)
    l = frame.Low.to_numpy(float)
    c = frame.Close.to_numpy(float)
    entry = _shift(o, 1)
    take = entry * (1 + tp)
    stop = entry * (1 - sl)
    exit_px = np.full(len(frame), np.nan)
    alive = np.isfinite(entry) & (entry > 0)
    for k in range(1, hold + 1):
        ok, hk, lk = _shift(o, k), _shift(h, k), _shift(l, k)
        alive &= np.isfinite(ok) & np.isfinite(hk) & np.isfinite(lk)
        gap_stop = alive & (ok <= stop) & (k > 1)
        exit_px[gap_stop] = ok[gap_stop]
        alive &= ~gap_stop
        hit_stop = alive & (lk <= stop)
        exit_px[hit_stop] = np.minimum(stop, ok)[hit_stop]
        alive &= ~hit_stop
        gap_take = alive & (ok >= take) & (k > 1)
        exit_px[gap_take] = ok[gap_take]
        alive &= ~gap_take
        hit_take = alive & (hk >= take)
        exit_px[hit_take] = take[hit_take]
        alive &= ~hit_take
    last_close = _shift(c, hold)
    timed = alive & np.isfinite(last_close)
    exit_px[timed] = last_close[timed]
    ret = exit_px / entry - 1 - COST
    ret[~np.isfinite(exit_px)] = np.nan
    return ret


def load_bars(tickers, chunk=100):
    frames = []
    for start in range(0, len(tickers), chunk):
        batch = tickers[start : start + chunk]
        raw = yf.download(batch, period="10y", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        for ticker in batch:
            try:
                bars = raw[ticker].dropna(subset=["Close"])
            except KeyError:
                continue
            if len(bars) < 300:
                continue
            close, volume = bars["Close"], bars["Volume"]
            avg_volume = volume.rolling(20).mean()
            dates = pd.DatetimeIndex(bars.index)
            if dates.tz is not None:
                dates = dates.tz_localize(None)
            frame = pd.DataFrame(
                {
                    "Date": dates,
                    "Ticker": ticker,
                    "Open": bars["Open"].to_numpy(),
                    "High": bars["High"].to_numpy(),
                    "Low": bars["Low"].to_numpy(),
                    "Close": close.to_numpy(),
                    "Price": close.to_numpy(),
                    "Return": close.pct_change().to_numpy(),
                    "Ret20": close.pct_change(20).to_numpy(),
                    "Above200": (close > close.rolling(200).mean()).to_numpy(),
                    "AvgVolume": avg_volume.to_numpy(),
                }
            )
            frame["R"] = simulate(frame, TAKE_PROFIT_PCT / 100, STOP_LOSS_PCT / 100, HOLD_DAYS)
            frames.append(frame.dropna(subset=["Return", "Ret20", "AvgVolume"]))
    return pd.concat(frames, ignore_index=True)


def describe(label, trades):
    trades = trades[trades.R.notna()]
    if trades.empty:
        print(f"{label}: no trades")
        return
    print(
        f"{label}: {len(trades)} trades | win {float((trades.R > 0).mean()) * 100:.1f}% | "
        f"avg {float(trades.R.mean()) * 100:+.2f}% | median {float(trades.R.median()) * 100:+.2f}%"
    )


def main():
    bars = load_bars(load_universe())
    liquid = bars[(bars.Price >= MIN_PRICE) & (bars.AvgVolume >= MIN_AVG_VOLUME)]
    signal = liquid[
        (liquid.Return <= DROP_THRESHOLD) & (liquid.Ret20 <= PULLBACK_20D) & (liquid.Above200 == True)  # noqa: E712
    ]
    print(f"{bars.Ticker.nunique()} stocks, {bars.Date.min().date()} to {bars.Date.max().date()}")
    print(f"Exit: +{TAKE_PROFIT_PCT:g}% / -{STOP_LOSS_PCT:g}% / {HOLD_DAYS} sessions, cost {COST * 100:.1f}% per trade\n")
    describe("Rule, 2016-2022", signal[signal.Date < SPLIT])
    describe("Rule, 2023-2026", signal[signal.Date >= SPLIT])
    describe("Random liquid stock/day, 2016-2022", liquid[liquid.Date < SPLIT])
    describe("Random liquid stock/day, 2023-2026", liquid[liquid.Date >= SPLIT])
    print("\nBy year (rule):")
    for year, group in signal.groupby(signal.Date.dt.year):
        describe(str(year), group)

    one_a_day = signal.sort_values(["Date", "Ret20"]).groupby("Date").head(1)
    print("\nOne trade per signal day (deepest 20-session drop):")
    describe("2016-2022", one_a_day[one_a_day.Date < SPLIT])
    describe("2023-2026", one_a_day[one_a_day.Date >= SPLIT])
    print(f"Signal on {signal.Date.nunique()} of {liquid.Date.nunique()} trading days")
    print("Uses today's S&P 500 members, so survivorship bias overstates these numbers.")


if __name__ == "__main__":
    main()
