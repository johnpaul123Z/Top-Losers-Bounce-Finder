import { useEffect, useMemo, useState } from "react";
import "./App.css";
import OptionsDashboard from "./OptionsDashboard.jsx";

const pct = (value, digits = 1) => `${Number(value).toFixed(digits)}%`;
const money = (value) => `$${Number(value ?? 0).toFixed(2)}`;
const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";
const DASHBOARD_TOKEN = import.meta.env.VITE_DASHBOARD_TOKEN ?? "";
const OCC_OPTION_RE = /^[A-Z]{1,6}\d{6}[CP]\d{8}$/;

const isOptionSymbol = (symbol) =>
  OCC_OPTION_RE.test(String(symbol ?? "").replace(/\s+/g, "").toUpperCase());

const isStockSymbol = (symbol) => Boolean(symbol) && !isOptionSymbol(symbol);

const formatWhen = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return `${d.toLocaleString("en-US", {
    timeZone: "America/Chicago",
    month: "numeric",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  })} CT`;
};

const positionSide = (side) =>
  String(side ?? "")
    .toLowerCase()
    .replace("positionside.", "") || "-";

const buildHeaders = () => {
  const headers = {};
  if (DASHBOARD_TOKEN) {
    headers["x-dashboard-token"] = DASHBOARD_TOKEN;
  }
  return headers;
};

const buildRealizedPnlSeries = (orders, fallbackTotalPnl = 0) => {
  const filled = (orders ?? [])
    .filter((o) => String(o.status ?? "").toLowerCase().includes("filled"))
    .filter((o) => Number(o.filledQty ?? o.qty ?? 0) > 0)
    .sort((a, b) => {
      const at = new Date(a.filledAt || a.submittedAt || 0).getTime();
      const bt = new Date(b.filledAt || b.submittedAt || 0).getTime();
      return at - bt;
    });

  const lotsBySymbol = new Map();
  let realized = 0;
  const points = [{ x: 0, y: 0, label: "Start" }];
  let step = 1;

  for (const o of filled) {
    const symbol = String(o.symbol ?? "");
    const side = String(o.side ?? "").toLowerCase();
    const qty = Number(o.filledQty ?? o.qty ?? 0);
    const price = Number(o.filledAvgPrice ?? 0);
    if (!symbol || qty <= 0 || price <= 0) continue;

    if (side.includes("buy")) {
      const lots = lotsBySymbol.get(symbol) ?? [];
      lots.push({ qty, price });
      lotsBySymbol.set(symbol, lots);
      continue;
    }

    if (side.includes("sell")) {
      let remaining = qty;
      const lots = lotsBySymbol.get(symbol) ?? [];
      while (remaining > 1e-9 && lots.length > 0) {
        const lot = lots[0];
        const matched = Math.min(remaining, lot.qty);
        realized += (price - lot.price) * matched;
        lot.qty -= matched;
        remaining -= matched;
        if (lot.qty <= 1e-9) lots.shift();
      }
      lotsBySymbol.set(symbol, lots);
      points.push({
        x: step,
        y: Number(realized.toFixed(2)),
        label: o.filledAt ? new Date(o.filledAt).toLocaleDateString() : `Trade ${step}`,
      });
      step += 1;
    }
  }

  if (points.length === 1) {
    points.push({ x: 1, y: Number(fallbackTotalPnl || 0), label: "Now" });
  }

  return points;
};

const buildClosedStockTrades = (orders) => {
  const filled = (orders ?? [])
    .filter((o) => String(o.status ?? "").toLowerCase().includes("filled"))
    .filter((o) => Number(o.filledQty ?? o.qty ?? 0) > 0)
    .filter((o) => isStockSymbol(o.symbol))
    .sort((a, b) => {
      const at = new Date(a.filledAt || a.submittedAt || 0).getTime();
      const bt = new Date(b.filledAt || b.submittedAt || 0).getTime();
      return at - bt;
    });

  const lotsBySymbol = new Map();
  const closed = [];

  for (const o of filled) {
    const symbol = String(o.symbol ?? "");
    const side = String(o.side ?? "").toLowerCase();
    const qty = Number(o.filledQty ?? o.qty ?? 0);
    const price = Number(o.filledAvgPrice ?? 0);
    if (!symbol || qty <= 0 || price <= 0) continue;

    if (side.includes("buy")) {
      const lots = lotsBySymbol.get(symbol) ?? [];
      lots.push({ qty, price, filledAt: o.filledAt || o.submittedAt || null });
      lotsBySymbol.set(symbol, lots);
      continue;
    }

    if (!side.includes("sell")) continue;

    let remaining = qty;
    let tradePnl = 0;
    let matchedQty = 0;
    let cost = 0;
    let boughtAt = null;
    const lots = lotsBySymbol.get(symbol) ?? [];
    while (remaining > 1e-9 && lots.length > 0) {
      const lot = lots[0];
      const matched = Math.min(remaining, lot.qty);
      tradePnl += (price - lot.price) * matched;
      cost += lot.price * matched;
      matchedQty += matched;
      if (!boughtAt) boughtAt = lot.filledAt;
      lot.qty -= matched;
      remaining -= matched;
      if (lot.qty <= 1e-9) lots.shift();
    }
    lotsBySymbol.set(symbol, lots);
    if (matchedQty <= 1e-9) continue;

    const pnl = Number(tradePnl.toFixed(2));
    closed.push({
      id: o.id || `${symbol}-${o.filledAt || closed.length}`,
      symbol,
      qty: matchedQty,
      entry: cost / matchedQty,
      exit: price,
      boughtAt,
      soldAt: o.filledAt || o.submittedAt || null,
      pnl,
      result: pnl > 0 ? "win" : pnl < 0 ? "loss" : "flat",
    });
  }

  return closed.sort((a, b) => {
    const at = new Date(a.soldAt || 0).getTime();
    const bt = new Date(b.soldAt || 0).getTime();
    return bt - at;
  });
};

function App() {
  const [tab, setTab] = useState(() =>
    typeof window !== "undefined" && window.location.hash === "#options"
      ? "options"
      : "bounce",
  );
  const [data, setData] = useState(null);
  const [trades, setTrades] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");

  const selectTab = (next) => {
    setTab(next);
    if (typeof window !== "undefined") {
      window.location.hash = next === "options" ? "options" : "bounce";
    }
  };

  useEffect(() => {
    const onHash = () => {
      setTab(window.location.hash === "#options" ? "options" : "bounce");
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    const load = async () => {
      try {
        const [resultsRes, tradesRes] = await Promise.all([
          fetch(`${API_BASE}/api/results`, { cache: "no-store", headers: buildHeaders() }),
          fetch(`${API_BASE}/api/trades`, { cache: "no-store", headers: buildHeaders() }),
        ]);
        if (!resultsRes.ok) {
          throw new Error(`Failed to load /api/results (${resultsRes.status})`);
        }
        if (!tradesRes.ok) {
          throw new Error(`Failed to load /api/trades (${tradesRes.status})`);
        }
        const [resultsPayload, tradesPayload] = await Promise.all([
          resultsRes.json(),
          tradesRes.json(),
        ]);
        setData(resultsPayload);
        setTrades(tradesPayload);
        setStatus("ready");
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unknown error");
        setStatus("error");
      }
    };
    load();
  }, []);

  const topFive = useMemo(() => data?.candidates?.slice(0, 5) ?? [], [data]);
  const closedStockTrades = useMemo(
    () => buildClosedStockTrades(trades?.allOrders ?? []),
    [trades?.allOrders],
  );
  const stockOpenPositions = useMemo(
    () => (trades?.openPositions ?? []).filter((p) => isStockSymbol(p.symbol)),
    [trades?.openPositions],
  );
  const stockRealizedPnl = useMemo(
    () => closedStockTrades.reduce((sum, trade) => sum + Number(trade.pnl ?? 0), 0),
    [closedStockTrades],
  );
  const pnlSeries = useMemo(
    () => buildRealizedPnlSeries(trades?.allOrders ?? [], trades?.summary?.totalPnl ?? 0),
    [trades?.allOrders, trades?.summary?.totalPnl],
  );
  const chart = useMemo(() => {
    const width = 520;
    const height = 180;
    const pad = 18;
    const ys = pnlSeries.map((p) => p.y);
    const minY = Math.min(...ys, 0);
    const maxY = Math.max(...ys, 0);
    const yRange = Math.max(maxY - minY, 1);
    const xMax = Math.max(pnlSeries.length - 1, 1);

    const toX = (i) => pad + (i / xMax) * (width - pad * 2);
    const toY = (y) => height - pad - ((y - minY) / yRange) * (height - pad * 2);
    const path = pnlSeries
      .map((p, i) => `${i === 0 ? "M" : "L"} ${toX(i).toFixed(2)} ${toY(p.y).toFixed(2)}`)
      .join(" ");
    const last = pnlSeries[pnlSeries.length - 1];
    return {
      width,
      height,
      path,
      zeroY: toY(0),
      lastX: toX(pnlSeries.length - 1),
      lastY: toY(last.y),
      lastLabel: last.label,
      lastValue: last.y,
    };
  }, [pnlSeries]);

  return (
    <div className="page">
      <div className="bg-glow bg-glow-1" />
      <div className="bg-glow bg-glow-2" />

      <main className="container">
        <nav className="top-nav" role="tablist" aria-label="Dashboard views">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "bounce"}
            className={tab === "bounce" ? "active" : ""}
            onClick={() => selectTab("bounce")}
          >
            Bounce Finder
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "options"}
            className={tab === "options" ? "active" : ""}
            onClick={() => selectTab("options")}
          >
            QQQ Options
          </button>
        </nav>

        {tab === "options" && <OptionsDashboard />}

        {tab === "bounce" && (
          <>
        <header className="hero card">
          <p className="eyebrow">Trading Dashboard</p>
          <h1>Top Losers Bounce Finder</h1>
          <p className="sub">
            A rules-based screen that finds S&amp;P 500 stocks pulling back
            hard while still in an uptrend, with a backtest you can rerun.
            The QQQ paper options desk is the other tab at the top.
          </p>
          <div className="pill-row">
            <span className="pill">React UI</span>
            <span className="pill">Python + yfinance</span>
            <span className="pill">Pullback Rules</span>
          </div>
        </header>

        {status === "loading" && <section className="card">Loading data...</section>}

        {status === "error" && (
          <section className="card error">
            Could not load API data: {error}
            <br />
            Check API URL/token env vars and backend health endpoint.
          </section>
        )}

        {status === "ready" && data && (
          <>
            <section className="grid stats">
              <article className="card stat">
                <p>Total Candidates</p>
                <h2>{data?.stats?.totalCandidates ?? 0}</h2>
              </article>
              <article className="card stat">
                <p>Average 20-Day Move</p>
                <h2>{pct(data?.stats?.avgDrop20 ?? 0, 1)}</h2>
              </article>
              <article className="card stat">
                <p>Largest Day Drop</p>
                <h2>{pct(data?.stats?.worstDay ?? 0, 1)}</h2>
              </article>
            </section>

            <section className="grid stats pnl-stats">
              <article className="card stat">
                <p>Realized P/L</p>
                <h2 className={(trades?.summary?.realizedPnl ?? 0) >= 0 ? "up" : "down"}>
                  ${Number(trades?.summary?.realizedPnl ?? 0).toFixed(2)}
                </h2>
              </article>
              <article className="card stat">
                <p>Unrealized P/L</p>
                <h2 className={(trades?.summary?.unrealizedPnl ?? 0) >= 0 ? "up" : "down"}>
                  ${Number(trades?.summary?.unrealizedPnl ?? 0).toFixed(2)}
                </h2>
              </article>
              <article className="card stat">
                <p>Total P/L</p>
                <h2 className={(trades?.summary?.totalPnl ?? 0) >= 0 ? "up" : "down"}>
                  ${Number(trades?.summary?.totalPnl ?? 0).toFixed(2)}
                </h2>
              </article>
            </section>

            <section className="grid split">
              <article className="card">
                <div className="table-head">
                  <h3>P&L Trend (Realized)</h3>
                  <p>
                    Latest:{" "}
                    <span className={chart.lastValue >= 0 ? "up" : "down"}>
                      {money(chart.lastValue)}
                    </span>
                  </p>
                </div>
                <div className="chart-wrap">
                  <svg viewBox={`0 0 ${chart.width} ${chart.height}`} className="pnl-chart" role="img">
                    <line
                      x1="0"
                      x2={chart.width}
                      y1={chart.zeroY}
                      y2={chart.zeroY}
                      className="chart-zero"
                    />
                    <path d={chart.path} className="chart-line" />
                    <circle cx={chart.lastX} cy={chart.lastY} r="4" className="chart-dot" />
                  </svg>
                </div>
                <p className="chart-caption">Last update point: {chart.lastLabel}</p>
              </article>

              <article className="card">
                <h3>Trading Plan</h3>
                <ul className="plan-list">
                  <li>Fully automated pipeline runs each morning with no manual stock selection.</li>
                  <li>The model refreshes and caches the ranked bounce candidates automatically.</li>
                  <li>At the open, the system buys about $5,000 of the deepest pullback that qualifies. Most days none does.</li>
                  <li>A stock qualifies after a 5%+ one-day drop while above its 200-day average and down 10%+ over 20 sessions.</li>
                  <li>Exits are set from the fill: 8% take-profit, 15% stop, closed after 15 market days.</li>
                  <li>Only one opening buy is placed per market day.</li>
                  <li>P/L, open positions, and order history update automatically in the dashboard.</li>
                </ul>
              </article>
            </section>

            <section className="grid split">
              <article className="card">
                <h3>Project Explanation</h3>
                <p>
                  This screen looks for S&amp;P 500 stocks that dropped hard
                  in one day but are still above their 200-day average. The
                  deepest 20-day pullback ranks first.
                </p>
                <p>
                  On 10 years of history, these setups won about 65% of the
                  time with an 8% target, 15% stop, and 15-day hold. Results
                  use today&apos;s index members and are not a guarantee.
                </p>
                <ul>
                  {data?.project?.signals?.map((signal) => (
                    <li key={signal}>{signal}</li>
                  ))}
                </ul>
                <h3>How Candidates Are Picked</h3>
                <p>
                  A stock qualifies when its last session closed down 5% or
                  more, it trades above its 200-day average, it is down 10% or
                  more over 20 sessions, it costs at least $5, and it averages
                  500,000 shares a day.
                </p>
              </article>

              <article className="card">
                <h3>Top 5 Quick View</h3>
                <div className="bars">
                  {topFive.map((row) => (
                    <div className="bar-row" key={row.Ticker}>
                      <div className="bar-head">
                        <strong>{row.Ticker}</strong>
                        <span>{pct(row.Drop20)}</span>
                      </div>
                      <div className="bar-track">
                        <div
                          className="bar-fill"
                          style={{ width: `${Math.max(0, Math.min(100, Math.abs(row.Drop20) * 2))}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </article>
            </section>

            <section className="card">
              <div className="table-head">
                <h3>Ranked Candidates</h3>
                <p>Generated: {new Date(data.generatedAt).toLocaleString()}</p>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Ticker</th>
                      <th>Day Move</th>
                      <th>Return</th>
                      <th>Volume Ratio</th>
                      <th>RSI</th>
                      <th>20-Day Move</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data?.candidates?.map((row) => (
                      <tr key={row.Ticker}>
                        <td>{row.Ticker}</td>
                        <td className="down">{pct(row.PctChange, 2)}</td>
                        <td className="down">{pct(row.Return, 2)}</td>
                        <td>{Number(row.VolumeRatio).toFixed(2)}x</td>
                        <td>{Number(row.RSI).toFixed(1)}</td>
                        <td>
                          <span className="score">{pct(row.Drop20, 1)}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="card">
              <div className="table-head">
                <h3>Stock Trades</h3>
                <p>
                  Stock realized P/L:{" "}
                  <span className={stockRealizedPnl >= 0 ? "up" : "down"}>
                    {money(stockRealizedPnl)}
                  </span>
                  {" · "}
                  {closedStockTrades.length} closed
                </p>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Qty</th>
                      <th>Entry</th>
                      <th>Exit</th>
                      <th>Bought (CT)</th>
                      <th>Sold (CT)</th>
                      <th>P/L</th>
                      <th>Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {closedStockTrades.length === 0 && (
                      <tr>
                        <td colSpan={8}>No closed stock trades.</td>
                      </tr>
                    )}
                    {closedStockTrades.map((trade) => (
                      <tr key={trade.id}>
                        <td>{trade.symbol}</td>
                        <td>{Number(trade.qty).toFixed(0)}</td>
                        <td>{money(trade.entry)}</td>
                        <td>{money(trade.exit)}</td>
                        <td>{formatWhen(trade.boughtAt)}</td>
                        <td>{formatWhen(trade.soldAt)}</td>
                        <td className={trade.pnl >= 0 ? "up" : "down"}>{money(trade.pnl)}</td>
                        <td className={trade.result === "win" ? "up" : trade.result === "loss" ? "down" : ""}>
                          {trade.result}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="card">
              <div className="table-head">
                <h3>Open Positions</h3>
                <p>{stockOpenPositions.length} active</p>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Side</th>
                      <th>Qty</th>
                      <th>Avg Entry</th>
                      <th>Current</th>
                      <th>Market Value</th>
                      <th>Cost Basis</th>
                      <th>Unrealized P/L</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stockOpenPositions.length === 0 && (
                      <tr>
                        <td colSpan={8}>No open stock positions.</td>
                      </tr>
                    )}
                    {stockOpenPositions.map((p) => (
                      <tr key={p.symbol}>
                        <td>{p.symbol}</td>
                        <td className={positionSide(p.side) === "long" ? "up" : "down"}>
                          {positionSide(p.side)}
                        </td>
                        <td>{Number(p.qty).toFixed(0)}</td>
                        <td>{money(p.avgEntryPrice)}</td>
                        <td>{money(p.currentPrice)}</td>
                        <td>{money(p.marketValue)}</td>
                        <td>{money(p.costBasis)}</td>
                        <td className={p.unrealizedPnl >= 0 ? "up" : "down"}>
                          {money(p.unrealizedPnl)} ({pct(p.unrealizedPnlPct, 2)})
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

          </>
        )}
          </>
        )}
      </main>
    </div>
  );
}

export default App;
