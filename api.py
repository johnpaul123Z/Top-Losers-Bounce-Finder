import os
import secrets
import threading
from base64 import b64decode
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import json

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

load_dotenv()


def should_run_options_bot_in_api() -> bool:
    """On Render the existing web service is what actually deploys; start the paper bot there."""
    flag = os.getenv("OPTIONS_BOT_IN_API", "").strip().lower()
    if flag in {"0", "false", "no", "off"}:
        return False
    if flag in {"1", "true", "yes", "on"}:
        return True
    return os.getenv("RENDER", "").lower() == "true"


def start_options_bot_background() -> None:
    from options_bot.bot import OptionsBot
    from options_bot.config import load_config
    from options_bot.logging_utils import setup_logging

    cfg = load_config()
    setup_logging(cfg.log_path)
    OptionsBot(cfg).run_forever()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if should_run_options_bot_in_api():
        threading.Thread(
            target=start_options_bot_background,
            name="qqq-options-paper-bot",
            daemon=True,
        ).start()
    yield


app = FastAPI(title="AI Bounce Finder API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def basic_auth_guard(request: Request, call_next):
    # Optional dashboard auth for all routes except health checks.
    username = os.getenv("DASHBOARD_USERNAME", "").strip()
    password = os.getenv("DASHBOARD_PASSWORD", "").strip()
    if not username or not password:
        return await call_next(request)
    if request.url.path == "/health":
        return await call_next(request)

    auth = request.headers.get("authorization", "")
    if not auth.startswith("Basic "):
        return JSONResponse(
            status_code=401,
            content={"detail": "Authentication required"},
            headers={"WWW-Authenticate": "Basic"},
        )
    try:
        decoded = b64decode(auth.split(" ", 1)[1]).decode("utf-8")
        provided_user, provided_pass = decoded.split(":", 1)
    except Exception:
        return JSONResponse(
            status_code=401,
            content={"detail": "Invalid auth header"},
            headers={"WWW-Authenticate": "Basic"},
        )
    if not (secrets.compare_digest(provided_user, username) and secrets.compare_digest(provided_pass, password)):
        return JSONResponse(
            status_code=401,
            content={"detail": "Unauthorized"},
            headers={"WWW-Authenticate": "Basic"},
        )
    return await call_next(request)


def require_dashboard_token(x_dashboard_token: Optional[str] = Header(default=None)) -> None:
    token = os.getenv("DASHBOARD_TOKEN", "").strip()
    if not token:
        return
    if x_dashboard_token != token:
        raise HTTPException(status_code=401, detail="Unauthorized")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


DATA_DIR = Path("data")
RESULTS_CACHE_PATH = DATA_DIR / "results.cache.json"


def empty_results_payload() -> dict:
    return {
        "generatedAt": now_iso(),
        "project": {
            "name": "AI Bounce Finder",
            "description": "Finds S&P 500 stocks that fell 5%+ in a day but remain in an uptrend after a 10%+ pullback.",
        },
        "stats": {"totalCandidates": 0, "avgDrop20": 0.0, "worstDay": 0.0},
        "candidates": [],
    }


def _load_cached_results() -> Optional[dict]:
    if not RESULTS_CACHE_PATH.exists():
        return None
    try:
        return json.loads(RESULTS_CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def _cache_is_for_today(payload: dict) -> bool:
    ts = payload.get("generatedAt")
    if not ts:
        return False
    try:
        generated = datetime.fromisoformat(ts)
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        return generated.astimezone(timezone.utc).date() == datetime.now(timezone.utc).date()
    except Exception:
        return False


def _rebuild_results_cache() -> dict:
    from main import build_rankings, export_json

    ranked = build_rankings(top_n=50)
    if ranked.empty:
        payload = empty_results_payload()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        RESULTS_CACHE_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
    export_json(ranked, str(RESULTS_CACHE_PATH))
    return json.loads(RESULTS_CACHE_PATH.read_text(encoding="utf-8"))


@app.get("/health")
def health() -> dict:
    return {"ok": True, "ts": now_iso()}


@app.get("/api/results")
def get_results(_: None = Depends(require_dashboard_token)) -> dict:
    # Serve cache; rebuild only if missing/stale, then reuse for rest of day.
    cached = _load_cached_results()
    if cached and _cache_is_for_today(cached):
        return cached
    try:
        return _rebuild_results_cache()
    except Exception:
        return cached or empty_results_payload()


@app.post("/api/refresh-results")
def refresh_results(_: None = Depends(require_dashboard_token)) -> dict:
    """
    Rebuild probability rankings and overwrite cache.
    Intended for cron/manual refresh, not for every page view.
    """
    return _rebuild_results_cache()


@app.get("/api/trades")
def get_trades(_: None = Depends(require_dashboard_token)) -> dict:
    from alpaca_reporting import export_trades_json
    from trade_top_pick import get_trading_client

    client = get_trading_client()
    # Use temp path to avoid exposing data as public static files.
    return export_trades_json(client, output_path="data/trades.cache.json")


@app.get("/api/options-bot")
def get_options_bot(_: None = Depends(require_dashboard_token)) -> dict:
    from options_bot.dashboard import build_options_snapshot

    try:
        return build_options_snapshot()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class TradeRequest(BaseModel):
    shares: int = 100
    min_prob: float = 0.0


@app.post("/api/trade-now")
def trade_now(req: TradeRequest, _: None = Depends(require_dashboard_token)) -> dict:
    from alpaca.trading.enums import OrderSide, TimeInForce
    from alpaca.trading.requests import MarketOrderRequest
    from main import build_rankings
    from trade_top_pick import get_trading_client

    ranked = build_rankings(top_n=50)
    if ranked.empty:
        raise HTTPException(status_code=400, detail="No stock meets the pullback rule today.")

    top = ranked.iloc[0]
    symbol = str(top["Ticker"])
    drop20 = float(top["Drop20"])

    client = get_trading_client()

    order = client.submit_order(
        MarketOrderRequest(
            symbol=symbol,
            qty=req.shares,
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY,
        )
    )
    return {
        "ok": True,
        "symbol": symbol,
        "shares": req.shares,
        "drop20": round(drop20, 2),
        "orderId": str(order.id),
        "status": str(order.status),
    }


DIST_DIR = Path(__file__).parent / "ui" / "dist"


_NO_STORE = {"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"}


@app.get("/")
def spa_index():
    index = DIST_DIR / "index.html"
    if index.exists():
        return FileResponse(index, headers=_NO_STORE)
    return {"message": "UI not built yet. Run: cd ui && npm run build"}


@app.get("/{full_path:path}")
def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path == "health":
        raise HTTPException(status_code=404, detail="Not found")
    candidate = DIST_DIR / full_path
    if candidate.exists() and candidate.is_file():
        return FileResponse(candidate)
    index = DIST_DIR / "index.html"
    if index.exists():
        return FileResponse(index, headers=_NO_STORE)
    raise HTTPException(status_code=404, detail="UI not built.")
