import argparse
import json
import warnings
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf
from ta.momentum import RSIIndicator

warnings.filterwarnings("ignore", category=FutureWarning)

# -----------------------------
# STRATEGY (see backtest.py)
# Buy the next open after a stock that closed down >= 5%, is still above its
# 200-day average, and is down >= 10% over 20 sessions. Exit at +8%, -15%,
# or after 15 sessions at the close.
# -----------------------------
TOP_N = 50
DROP_THRESHOLD = -0.05
PULLBACK_20D = -0.10
MIN_PRICE = 5.0
MIN_AVG_VOLUME = 500_000
TAKE_PROFIT_PCT = 8.0
STOP_LOSS_PCT = 15.0
HOLD_DAYS = 15
UNIVERSE_PATH = Path(__file__).parent / "universe_sp500.txt"

# Backtest of this exact rule on 498 current S&P 500 names, 2016-11 to 2026-11.
# Net of 0.1% cost. Tuned on 2016-2022, checked on 2023-2026.
BACKTEST = {
    "universe": "498 current S&P 500 stocks, daily bars, 10 years",
    "rule": "Close down 5%+, above 200-day average, down 10%+ over 20 sessions",
    "exit": "Next-open entry, +8% target, -15% stop, 15-session time exit",
    "train": {"years": "2016-2022", "trades": 548, "winRatePct": 65.1, "avgReturnPct": 1.16},
    "test": {"years": "2023-2026", "trades": 679, "winRatePct": 64.7, "avgReturnPct": 1.10},
    "caveat": "Uses today's index members, so it overstates results. Past results do not guarantee future results.",
}


def load_universe() -> list:
    if not UNIVERSE_PATH.exists():
        raise RuntimeError(f"Missing {UNIVERSE_PATH.name}.")
    symbols = [line.strip() for line in UNIVERSE_PATH.read_text(encoding="utf-8").splitlines()]
    return [s for s in symbols if s]


def _naive_dates(index) -> pd.DatetimeIndex:
    dates = pd.DatetimeIndex(index)
    if dates.tz is not None:
        dates = dates.tz_localize(None)
    return dates


def _features(frame: pd.DataFrame, ticker: str) -> pd.DataFrame:
    frame = frame.dropna(subset=["Close"])
    if len(frame) < 230:
        return pd.DataFrame()
    close, volume = frame["Close"], frame["Volume"]
    avg_volume = volume.rolling(20).mean()
    out = pd.DataFrame(
        {
            "Date": _naive_dates(frame.index),
            "Ticker": ticker,
            "Price": close.to_numpy(),
            "Return": close.pct_change().to_numpy(),
            "Ret20": close.pct_change(20).to_numpy(),
            "Above200": (close > close.rolling(200).mean()).to_numpy(),
            "AvgVolume": avg_volume.to_numpy(),
            "VolumeRatio": (volume / avg_volume).to_numpy(),
            "RSI": RSIIndicator(close, window=14).rsi().to_numpy(),
        }
    )
    return out.dropna(subset=["Return", "Ret20", "AvgVolume"])


def fetch_history(tickers: list, period: str = "2y", chunk: int = 100) -> pd.DataFrame:
    frames = []
    for start in range(0, len(tickers), chunk):
        batch = tickers[start : start + chunk]
        try:
            raw = yf.download(
                batch, period=period, auto_adjust=True, progress=False, group_by="ticker", threads=True
            )
        except Exception as exc:
            print(f"Download failed for batch starting at {start}: {exc}")
            continue
        for ticker in batch:
            try:
                frame = raw[ticker] if len(batch) > 1 else raw
            except KeyError:
                continue
            features = _features(frame, ticker)
            if not features.empty:
                frames.append(features)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _chicago_today() -> pd.Timestamp:
    now = pd.Timestamp.now(tz="America/Chicago")
    return pd.Timestamp(now.year, now.month, now.day)


def select_signals(history: pd.DataFrame) -> pd.DataFrame:
    """
    The signal is each stock's last completed session before today.
    The morning order buys the next open, which is what the backtest measured.
    """
    today = _chicago_today()
    rows = []
    for _, frame in history.groupby("Ticker"):
        completed = frame[frame["Date"] < today].sort_values("Date")
        if completed.empty:
            continue
        rows.append(completed.iloc[-1])
    if not rows:
        return pd.DataFrame()
    latest = pd.DataFrame(rows)
    keep = (
        (latest["Return"] <= DROP_THRESHOLD)
        & (latest["Ret20"] <= PULLBACK_20D)
        & (latest["Above200"] == True)  # noqa: E712
        & (latest["Price"] >= MIN_PRICE)
        & (latest["AvgVolume"] >= MIN_AVG_VOLUME)
    )
    return latest[keep].sort_values("Ret20").reset_index(drop=True)


def build_rankings(top_n: int = TOP_N) -> pd.DataFrame:
    print("Loading the S&P 500 universe...")
    tickers = load_universe()
    print(f"Downloading history for {len(tickers)} symbols...")
    history = fetch_history(tickers)
    if history.empty:
        return pd.DataFrame()

    signals = select_signals(history)
    if signals.empty:
        return pd.DataFrame()

    out = pd.DataFrame(
        {
            "Ticker": signals["Ticker"],
            "PctChange": (signals["Return"] * 100).round(2),
            "Return": (signals["Return"] * 100).round(2),
            "Drop20": (signals["Ret20"] * 100).round(2),
            "VolumeRatio": signals["VolumeRatio"].round(2),
            "RSI": signals["RSI"].round(1),
            "Price": signals["Price"].round(2),
            "AvgVolume": signals["AvgVolume"].round(0),
        }
    )
    return out.head(top_n).reset_index(drop=True)


def export_json(data: pd.DataFrame, output_path: str) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "project": {
            "name": "AI Bounce Finder",
            "description": (
                "Finds stocks that fell 5%+ in a day, are still above their 200-day average, "
                "and are down 10%+ over 20 sessions. Deepest pullback ranks first."
            ),
            "model": "Rule-based pullback screen",
            "signals": [
                "Closed down 5% or more",
                "Above the 200-day average",
                "Down 10% or more over 20 sessions",
                f"Price at least ${MIN_PRICE:.0f}",
                f"Average volume at least {MIN_AVG_VOLUME:,}",
            ],
            "backtest": BACKTEST,
            "thresholds": {
                "dropThresholdPct": DROP_THRESHOLD * 100,
                "pullback20dPct": PULLBACK_20D * 100,
                "takeProfitPct": TAKE_PROFIT_PCT,
                "stopLossPct": STOP_LOSS_PCT,
                "holdDays": HOLD_DAYS,
            },
        },
        "stats": {
            "totalCandidates": int(len(data)),
            "avgDrop20": round(float(data["Drop20"].mean()), 2) if not data.empty else 0.0,
            "worstDay": round(float(data["Return"].min()), 2) if not data.empty else 0.0,
        },
        "candidates": data.to_dict(orient="records"),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved JSON output to: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Find pullbacks in uptrending S&P 500 stocks.")
    parser.add_argument("--top-n", type=int, default=TOP_N, help="Maximum candidates to list.")
    parser.add_argument(
        "--json-out",
        type=str,
        default="",
        help="Optional path to write results JSON (for UI).",
    )
    args = parser.parse_args()

    ranked = build_rankings(top_n=args.top_n)

    if ranked.empty:
        print("No stock meets the pullback rule today.")
        return

    print("\nPullback candidates (deepest 20-session drop first):")
    print(ranked.head(10).to_string(index=False))

    if args.json_out:
        export_json(ranked, args.json_out)


if __name__ == "__main__":
    main()
