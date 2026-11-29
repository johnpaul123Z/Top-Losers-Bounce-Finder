import argparse
import json
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import yfinance as yf
from sklearn.ensemble import RandomForestClassifier
from ta.momentum import RSIIndicator
from ta.volatility import AverageTrueRange

warnings.filterwarnings("ignore", category=FutureWarning)

# -----------------------------
# SETTINGS
# -----------------------------
TOP_N = 50
DROP_THRESHOLD = -0.05          # signal day closed down at least 5%
BOUNCE_TARGET = 0.03            # take-profit: +3% from the next open
STOP_LOSS = 0.02                # stop: -2% from the next open
HOLD_DAYS = 3                   # entry day plus the next two sessions
MIN_PRICE = 5.0
MIN_AVG_VOLUME = 500_000
LOOKBACK_PERIOD = "2y"
FEATURES = ["RSI", "ATR_PCT", "VolumeRatio", "Dist_MA20", "LowerWick", "Return"]
MODEL_PATH = Path("models/bounce_model.joblib")
_LAST_MODEL_REPORT = None


def fetch_symbol_universe(top_n: int = TOP_N) -> list:
    """
    Liquid names that can contain yesterday's large losers.
    Today's loser list alone misses a stock that already bounced overnight.
    """
    symbols = []
    for screen, count in (("day_losers", top_n), ("most_actives", max(25, top_n // 2))):
        payload = yf.screen(screen, count=count)
        for quote in payload.get("quotes", []):
            symbol = quote.get("symbol")
            if symbol and symbol not in symbols:
                symbols.append(symbol)
    if not symbols:
        raise RuntimeError("No screener symbols returned.")
    return symbols


def _session_dates(index) -> pd.Series:
    dates = pd.to_datetime(index)
    if getattr(dates, "tz", None) is not None:
        dates = dates.tz_localize(None)
    return pd.Series(dates, index=index)


def _trade_outcomes(open_: pd.Series, high: pd.Series, low: pd.Series) -> np.ndarray:
    """
    1 when the 3% target trades before the 2% stop within 3 sessions.
    Entry is the next session's open. Same-day stop and target counts as a loss.
    """
    opens = open_.to_numpy(dtype=float)
    highs = high.to_numpy(dtype=float)
    lows = low.to_numpy(dtype=float)
    out = np.full(len(opens), np.nan)
    last_signal = len(opens) - HOLD_DAYS
    for i in range(max(last_signal, 0)):
        entry = opens[i + 1]
        if not np.isfinite(entry) or entry <= 0:
            continue
        take_profit = entry * (1 + BOUNCE_TARGET)
        stop = entry * (1 - STOP_LOSS)
        result = 0.0
        for j in range(i + 1, i + 1 + HOLD_DAYS):
            if lows[j] <= stop:
                result = 0.0
                break
            if highs[j] >= take_profit:
                result = 1.0
                break
        out[i] = result
    return out


def build_features_for_ticker(ticker: str) -> pd.DataFrame:
    """
    Create model features + labels for one ticker.
    """
    df = yf.download(ticker, period=LOOKBACK_PERIOD, auto_adjust=True, progress=False)
    if df.empty or len(df) < 60:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    def col1d(name: str) -> pd.Series:
        col = df[name]
        if isinstance(col, pd.DataFrame):
            return col.iloc[:, 0]
        return col

    close = col1d("Close")
    open_ = col1d("Open")
    high = col1d("High")
    low = col1d("Low")
    volume = col1d("Volume")

    df["Date"] = _session_dates(df.index).to_numpy()
    df["Return"] = close.pct_change()
    df["RSI"] = RSIIndicator(close, window=14).rsi()
    atr = AverageTrueRange(high, low, close, window=14)
    df["ATR_PCT"] = atr.average_true_range() / close
    df["AvgVolume"] = volume.rolling(20).mean()
    df["VolumeRatio"] = volume / df["AvgVolume"]
    df["Price"] = close
    df["MA20"] = close.rolling(20).mean()
    df["Dist_MA20"] = (close - df["MA20"]) / df["MA20"]

    candle_range = (high - low).replace(0, pd.NA)
    df["LowerWick"] = (close - low) / candle_range

    df["Bounce"] = _trade_outcomes(open_, high, low)
    df["BigDrop"] = df["Return"] <= DROP_THRESHOLD
    df["Ticker"] = ticker
    keep_cols = [
        "Date",
        "Return",
        "RSI",
        "ATR_PCT",
        "VolumeRatio",
        "Dist_MA20",
        "LowerWick",
        "Bounce",
        "BigDrop",
        "Ticker",
        "Price",
        "AvgVolume",
    ]
    # Keep the newest bars even though their trade outcome is still unknown.
    return df[keep_cols].dropna(subset=FEATURES + ["Price", "AvgVolume", "Return"])


def _labeled_drops(history: pd.DataFrame) -> pd.DataFrame:
    labeled = history[history["BigDrop"] & history["Bounce"].notna()].copy()
    return labeled.dropna(subset=FEATURES)


def train_model(history: pd.DataFrame) -> RandomForestClassifier:
    dataset = _labeled_drops(history)
    if dataset.empty:
        raise RuntimeError("No completed drop trades available for training.")
    if dataset["Bounce"].nunique() < 2:
        raise RuntimeError("Training labels contain only one class; need more diverse data.")

    X = dataset[FEATURES]
    y = dataset["Bounce"].astype(int)

    model = RandomForestClassifier(
        n_estimators=400,
        max_depth=7,
        min_samples_leaf=15,
        random_state=42,
        class_weight="balanced_subsample",
    )
    model.fit(X, y)
    return model


def _chicago_today() -> pd.Timestamp:
    now = pd.Timestamp.now(tz="America/Chicago")
    return pd.Timestamp(now.year, now.month, now.day)


def select_signal_rows(history: pd.DataFrame) -> pd.DataFrame:
    """
    Last completed session before today. That session is the drop day.
    The morning order is the next open, which matches the training label.
    """
    today = _chicago_today()
    rows = []
    for _, frame in history.groupby("Ticker"):
        frame = frame.sort_values("Date")
        completed = frame[frame["Date"] < today]
        signal = completed.iloc[-1] if not completed.empty else frame.iloc[-1]
        if float(signal["Return"]) > DROP_THRESHOLD:
            continue
        rows.append(signal)
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)


def walk_forward_report(history: pd.DataFrame) -> dict:
    """
    Train on older drops, score the next slice, and compare with buying every liquid 5% drop.
    """
    labeled = _labeled_drops(history)
    labeled = labeled[(labeled["Price"] >= MIN_PRICE) & (labeled["AvgVolume"] >= MIN_AVG_VOLUME)]
    labeled = labeled.sort_values("Date")
    dates = labeled["Date"].drop_duplicates().sort_values().to_list()
    folds = []
    if len(dates) >= 80:
        for start_frac in (0.50, 0.62, 0.74, 0.86):
            train_end = dates[int(len(dates) * start_frac)]
            test_end = dates[min(len(dates) - 1, int(len(dates) * (start_frac + 0.12)))]
            train = labeled[labeled["Date"] <= train_end]
            test = labeled[(labeled["Date"] > train_end) & (labeled["Date"] <= test_end)]
            if train["Bounce"].nunique() < 2 or len(test) < 15:
                continue
            model = train_model(train)
            proba = model.predict_proba(test[FEATURES])[:, 1]
            picked = test[proba >= 0.60]
            folds.append(
                {
                    "testTrades": int(len(test)),
                    "baseWinRate": round(float(test["Bounce"].mean()) * 100, 1),
                    "modelTrades": int(len(picked)),
                    "modelWinRate": round(float(picked["Bounce"].mean()) * 100, 1) if len(picked) else None,
                }
            )

    base_n = sum(fold["testTrades"] for fold in folds)
    model_n = sum(fold["modelTrades"] for fold in folds)
    base_rate = (
        round(sum(fold["baseWinRate"] * fold["testTrades"] for fold in folds) / base_n, 1) if base_n else None
    )
    model_rate = None
    if model_n:
        weighted = 0.0
        for fold in folds:
            if fold["modelWinRate"] is not None:
                weighted += fold["modelWinRate"] * fold["modelTrades"]
        model_rate = round(weighted / model_n, 1)
    report = {
        "label": "Next-open entry, 3% target before 2% stop, 3 sessions",
        "folds": folds,
        "baseTrades": base_n,
        "baseWinRate": base_rate,
        "modelTrades": model_n,
        "modelWinRate": model_rate,
        "beatsBase": bool(model_rate is not None and base_rate is not None and model_n >= 30 and model_rate > base_rate),
    }
    print(
        "Walk-forward: "
        f"score>=60 win rate {model_rate}% on {model_n} trades; "
        f"every liquid 5% drop {base_rate}% on {base_n} trades; "
        f"beats base={report['beatsBase']}"
    )
    return report


def load_model():
    if not MODEL_PATH.exists():
        return None
    try:
        bundle = joblib.load(MODEL_PATH)
    except Exception as exc:
        print(f"Could not load saved model ({exc}). Retraining.")
        return None
    if bundle.get("features") != FEATURES:
        print("Saved model features do not match this code. Retraining.")
        return None
    return bundle


def save_model(model: RandomForestClassifier, report: dict) -> None:
    global _LAST_MODEL_REPORT
    _LAST_MODEL_REPORT = report
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": model,
            "features": FEATURES,
            "trainedAt": datetime.now(timezone.utc).isoformat(),
            "report": report,
        },
        MODEL_PATH,
    )
    print(f"Saved model to {MODEL_PATH}")


def model_for_scoring(history: pd.DataFrame, retrain: bool = False) -> RandomForestClassifier:
    global _LAST_MODEL_REPORT
    bundle = None if retrain else load_model()
    if bundle is not None:
        _LAST_MODEL_REPORT = bundle.get("report")
        print(f"Using saved model trained at {bundle.get('trainedAt')}")
        return bundle["model"]
    print("Training a new model and running the walk-forward check...")
    model = train_model(history)
    save_model(model, walk_forward_report(history))
    return model


def score_signal_rows(history: pd.DataFrame, model: RandomForestClassifier) -> pd.DataFrame:
    signals = select_signal_rows(history)
    if signals.empty:
        return signals
    signals = signals.copy()
    signals["BounceProb"] = model.predict_proba(signals[FEATURES])[:, 1]
    return signals.sort_values("BounceProb", ascending=False)


def build_rankings(top_n: int = TOP_N, retrain: bool = False) -> pd.DataFrame:
    print("Pulling the symbol universe...")
    tickers = fetch_symbol_universe(top_n=top_n)
    print(f"Found {len(tickers)} symbols. Downloading history and building features...")

    all_frames = []
    for ticker in tickers:
        frame = build_features_for_ticker(ticker)
        if not frame.empty:
            all_frames.append(frame)

    if not all_frames:
        return pd.DataFrame()

    history = pd.concat(all_frames, ignore_index=True)
    model = model_for_scoring(history, retrain=retrain)
    ranked = score_signal_rows(history, model)
    if ranked.empty:
        return pd.DataFrame()

    cols = ["Ticker", "Return", "VolumeRatio", "RSI", "BounceProb", "Price", "AvgVolume"]
    out = ranked[cols].copy()
    out["PctChange"] = (out["Return"] * 100).round(2)
    out["Price"] = out["Price"].round(2)
    out["AvgVolume"] = out["AvgVolume"].round(0)
    out["Return"] = (out["Return"] * 100).round(2)
    out["BounceProb"] = (out["BounceProb"] * 100).round(1)
    out = out.sort_values("BounceProb", ascending=False).reset_index(drop=True)
    return out


def export_json(data: pd.DataFrame, output_path: str) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "project": {
            "name": "AI Bounce Finder",
            "description": "Scores the last completed 5% drop. A win is a 3% target before a 2% stop within 3 sessions, entered at the next open.",
            "model": "RandomForestClassifier",
            "signals": FEATURES,
            "modelReport": _LAST_MODEL_REPORT,
            "thresholds": {
                "topN": TOP_N,
                "dropThresholdPct": DROP_THRESHOLD * 100,
                "bounceTargetPct": BOUNCE_TARGET * 100,
                "stopLossPct": STOP_LOSS * 100,
                "holdDays": HOLD_DAYS,
            },
        },
        "stats": {
            "totalCandidates": int(len(data)),
            "avgBounceProb": round(float(data["BounceProb"].mean()), 2) if not data.empty else 0.0,
            "highConfidenceCount": int((data["BounceProb"] >= 60).sum()) if not data.empty else 0,
        },
        "candidates": data.to_dict(orient="records"),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved JSON output to: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Find top losers likely to bounce.")
    parser.add_argument("--top-n", type=int, default=TOP_N, help="Number of top losers to pull.")
    parser.add_argument(
        "--json-out",
        type=str,
        default="",
        help="Optional path to write results JSON (for UI).",
    )
    parser.add_argument(
        "--retrain",
        action="store_true",
        help="Refit the saved model and print the walk-forward check.",
    )
    args = parser.parse_args()

    ranked = build_rankings(top_n=args.top_n, retrain=args.retrain)

    if ranked.empty:
        print("No qualifying losers today after feature checks.")
        return

    out = ranked.head(10).copy()
    print("\nTop bounce candidates (AI model probability):")
    print(out.to_string(index=False))

    if args.json_out:
        export_json(ranked, args.json_out)


if __name__ == "__main__":
    main()