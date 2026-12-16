import { useEffect, useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";
const DASHBOARD_TOKEN = import.meta.env.VITE_DASHBOARD_TOKEN ?? "";
const POLL_MS = 5000;

const money = (value, digits = 2) => {
  const n = Number(value ?? 0);
  const sign = n < 0 ? "-" : "";
  return `${sign}$${Math.abs(n).toFixed(digits)}`;
};

const pnlClass = (value) => (Number(value ?? 0) >= 0 ? "up" : "down");

const buildHeaders = () => {
  const headers = {};
  if (DASHBOARD_TOKEN) headers["x-dashboard-token"] = DASHBOARD_TOKEN;
  return headers;
};

const formatWhen = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString();
};

const formatDay = (iso) => {
  if (!iso) return "—";
  const [year, month, day] = String(iso).split("-").map(Number);
  if (!year || !month || !day) return String(iso);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
};

function minuteKey(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  d.setSeconds(0, 0);
  return d.getTime();
}

function tradeMarkers(bars, fills) {
  const indexByMinute = new Map();
  bars.forEach((bar, i) => {
    const key = minuteKey(bar.t);
    if (key != null) indexByMinute.set(key, i);
  });
  const placed = [];
  (fills ?? []).forEach((fill) => {
    const key = minuteKey(fill.filledAt);
    if (key == null) return;
    let index = indexByMinute.get(key);
    if (index == null) {
      let best = null;
      let bestDiff = 90 * 1000;
      indexByMinute.forEach((i, barKey) => {
        const diff = Math.abs(barKey - key);
        if (diff <= bestDiff) {
          bestDiff = diff;
          best = i;
        }
      });
      index = best;
    }
    if (index == null) return;
    placed.push({ ...fill, index });
  });
  const stacks = new Map();
  return placed.map((fill) => {
    const stackKey = `${fill.index}:${fill.side}`;
    const stack = stacks.get(stackKey) ?? 0;
    stacks.set(stackKey, stack + 1);
    return { ...fill, stack };
  });
}

function EmaChart({ bars, fills }) {
  if (!bars?.length) {
    return <p className="chart-caption">Waiting for 1-minute bars.</p>;
  }
  const width = 720;
  const height = 360;
  const pad = { l: 8, r: 56, t: 28, b: 32 };
  const prices = bars.flatMap((bar) => [bar.h, bar.l, bar.ema, bar.ema5].filter((value) => value != null));
  const min = Math.min(...prices);
  const max = Math.max(...prices);
  const span = Math.max(max - min, 0.05);
  const innerW = width - pad.l - pad.r;
  const innerH = height - pad.t - pad.b;
  const xAt = (i) => pad.l + ((i + 0.5) / bars.length) * innerW;
  const yAt = (price) => pad.t + (1 - (price - min) / span) * innerH;
  const body = Math.max(2, (innerW / bars.length) * 0.62);
  const linePath = (key) =>
    bars
      .map((bar, i) => (bar[key] == null ? null : `${i === 0 || bars[i - 1][key] == null ? "M" : "L"} ${xAt(i).toFixed(2)} ${yAt(bar[key]).toFixed(2)}`))
      .filter(Boolean)
      .join(" ");
  const emaPath = linePath("ema");
  const ema5Path = linePath("ema5");
  const ticks = [0, Math.floor(bars.length / 2), bars.length - 1];
  const last = bars[bars.length - 1];
  const markers = tradeMarkers(bars, fills);
  const markerPoint = (marker) => {
    const bar = bars[marker.index];
    const buy = marker.side === "buy";
    const y = buy ? yAt(bar.l) + 16 + marker.stack * 22 : yAt(bar.h) - 16 - marker.stack * 22;
    return { x: xAt(marker.index), y: Math.max(18, Math.min(height - pad.b - 16, y)), buy };
  };

  return (
    <div className="chart-wrap">
      <svg viewBox={`0 0 ${width} ${height}`} className="ema-chart" role="img" aria-label="QQQ 1-minute bars, 200 EMA, and 5 EMA">
        {[min, (min + max) / 2, max].map((price) => (
          <g key={price}>
            <line x1={pad.l} x2={width - pad.r} y1={yAt(price)} y2={yAt(price)} className="chart-zero" />
            <text x={width - pad.r + 6} y={yAt(price) + 4} className="chart-label">
              {price.toFixed(2)}
            </text>
          </g>
        ))}
        {bars.map((bar, i) => {
          const up = bar.c >= bar.o;
          const color = up ? "#22c55e" : "#f43f5e";
          const high = yAt(bar.h);
          const low = yAt(bar.l);
          const top = yAt(Math.max(bar.o, bar.c));
          const bottom = yAt(Math.min(bar.o, bar.c));
          return (
            <g key={bar.t}>
              <line x1={xAt(i)} x2={xAt(i)} y1={high} y2={low} stroke={color} strokeWidth="1" />
              <rect
                x={xAt(i) - body / 2}
                y={top}
                width={body}
                height={Math.max(bottom - top, 1)}
                fill={color}
              />
            </g>
          );
        })}
        <path d={ema5Path} className="ema-fast-line" />
        <path d={emaPath} className="ema-line" />
        {markers.map((marker) => {
          const { x, y, buy } = markerPoint(marker);
          const points = buy
            ? `${x},${y - 8} ${x - 7},${y + 6} ${x + 7},${y + 6}`
            : `${x},${y + 8} ${x - 7},${y - 6} ${x + 7},${y - 6}`;
          const when = new Date(marker.filledAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
          const label = `${buy ? "Buy" : "Sell"} ${Number(marker.qty)} ${marker.optionType || ""} ${marker.symbol} @ ${money(marker.price)} ${when}`;
          return (
            <g key={marker.id || `${marker.filledAt}-${marker.side}-${marker.symbol}`}>
              <polygon points={points} fill={buy ? "#22c55e" : "#f43f5e"} stroke="#0f172a" strokeWidth="1">
                <title>{label}</title>
              </polygon>
              <text x={x} y={buy ? y + 18 : y - 12} textAnchor="middle" className="chart-trade-label">
                {Number(marker.qty)}
              </text>
            </g>
          );
        })}
        {ticks.map((i) => (
          <text key={bars[i].t} x={xAt(i)} y={height - 8} textAnchor="middle" className="chart-label">
            {new Date(bars[i].t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
          </text>
        ))}
      </svg>
      <p className="chart-caption">
        200 EMA {last.ema != null ? money(last.ema) : "—"} · 5 EMA {last.ema5 != null ? money(last.ema5) : "—"} · last close {money(last.c)}
        {" · "}
        {markers.length} fills · green buy · red sell
      </p>
    </div>
  );
}

function OptionsDashboard({ embedded = false }) {
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/options-bot`, {
          cache: "no-store",
          headers: buildHeaders(),
        });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail || `Failed to load /api/options-bot (${res.status})`);
        }
        const payload = await res.json();
        if (cancelled) return;
        setData(payload);
        setStatus("ready");
        setError("");
        setUpdatedAt(new Date());
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Unknown error");
        setStatus((prev) => (prev === "ready" ? "ready" : "error"));
      }
    };
    load();
    const id = setInterval(load, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  const positions = data?.positions ?? [];
  const fills = data?.recentFills ?? [];
  const daily = data?.summary?.dailyPnl ?? [];
  const open = Boolean(data?.clock?.isOpen && data?.clock?.regularHours);
  const halted = Boolean(data?.bot?.profitsSecured);

  return (
    <>
      {embedded ? (
        <section className="card options-embed-head">
          <div className="table-head">
            <h3>QQQ Options (paper)</h3>
            <p>{updatedAt ? `Updated ${updatedAt.toLocaleTimeString()}` : "Live P/L and positions"}</p>
          </div>
          <div className="pill-row">
            <span className={`pill ${open ? "pill-live" : ""}`}>{open ? "RTH open" : "Session closed"}</span>
            <span className="pill">Paper {data?.account?.accountNumber || "—"}</span>
            <span className="pill">QQQ {data?.qqqPrice != null ? money(data.qqqPrice, 2) : "—"}</span>
            <span className={`pill ${halted ? "pill-halt" : ""}`}>
              {halted ? "Halted after TP" : `Size ${data?.bot?.size ?? 1}`}
            </span>
          </div>
        </section>
      ) : (
      <header className="hero card">
        <p className="eyebrow">Paper trading · QQQ 1m EMA</p>
        <h1>QQQ Options Desk</h1>
        <p className="sub">
          Live Alpaca paper positions and P/L. Buy a 200 EMA cross, sell a 5 EMA cross.
          Polls every 5 seconds. Live trading is disabled.
        </p>
        <div className="pill-row">
          <span className={`pill ${open ? "pill-live" : ""}`}>{open ? "RTH open" : "Session closed"}</span>
          <span className="pill">Paper {data?.account?.accountNumber || "—"}</span>
          <span className="pill">QQQ {data?.qqqPrice != null ? money(data.qqqPrice, 2) : "—"}</span>
          <span className={`pill ${halted ? "pill-halt" : ""}`}>
            {halted ? "Halted after TP" : `Size ${data?.bot?.size ?? 1}`}
          </span>
        </div>
        {updatedAt && (
          <p className="chart-caption">Updated {updatedAt.toLocaleTimeString()}</p>
        )}
      </header>
      )}

      {status === "loading" && <section className="card">Loading paper account…</section>}
      {status === "error" && (
        <section className="card error">
          Could not load options snapshot: {error}
        </section>
      )}
      {status === "ready" && error && (
        <section className="card error">Refresh failed: {error}</section>
      )}

      {status === "ready" && data && (
        <>
          <section className="card">
            <div className="table-head">
              <h3>QQQ 1-minute, 200 EMA, and 5 EMA</h3>
              <p>From 7:00 AM CT</p>
            </div>
            <EmaChart bars={data.bars ?? []} fills={data.dayFills ?? data.recentFills ?? []} />
          </section>

          <section className="grid stats pnl-stats">
            <article className="card stat">
              <p>Today</p>
              <h2 className={pnlClass(data.summary?.todayPnl)}>{money(data.summary?.todayPnl)}</h2>
            </article>
            <article className="card stat">
              <p>Options unrealized</p>
              <h2 className={pnlClass(data.summary?.unrealizedPnl)}>{money(data.summary?.unrealizedPnl)}</h2>
            </article>
            <article className="card stat">
              <p>Options realized</p>
              <h2 className={pnlClass(data.summary?.realizedPnl)}>{money(data.summary?.realizedPnl)}</h2>
            </article>
            <article className="card stat">
              <p>Options total P/L</p>
              <h2 className={pnlClass(data.summary?.totalPnl)}>{money(data.summary?.totalPnl)}</h2>
            </article>
          </section>

          <section className="grid split">
            <article className="card">
              <div className="table-head">
                <h3>Live option positions</h3>
                <p>{data.summary?.openPositions ?? 0} open</p>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Contract</th>
                      <th>Type</th>
                      <th>Strike</th>
                      <th>Expiry</th>
                      <th>Qty</th>
                      <th>Entry</th>
                      <th>Mark</th>
                      <th>Unrealized</th>
                    </tr>
                  </thead>
                  <tbody>
                    {positions.length === 0 && (
                      <tr>
                        <td colSpan={8}>
                          No open options. Waiting for a 1m EMA cross above 200 (calls) or below (puts).
                        </td>
                      </tr>
                    )}
                    {positions.map((p) => (
                      <tr key={p.symbol}>
                        <td className="mono">{p.symbol}</td>
                        <td className={p.optionType === "call" ? "up" : "down"}>
                          {(p.optionType || "—").toUpperCase()}
                        </td>
                        <td>{p.strike != null ? money(p.strike, 0) : "—"}</td>
                        <td>{p.expiration || "—"}</td>
                        <td>{Number(p.qty).toFixed(0)}</td>
                        <td>{money(p.avgEntryPrice, 2)}</td>
                        <td>{money(p.currentPrice, 2)}</td>
                        <td className={pnlClass(p.unrealizedPnl)}>
                          {money(p.unrealizedPnl)} ({Number(p.unrealizedPnlPct).toFixed(1)}%)
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>

            <article className="card">
              <h3>Bot</h3>
              <ul className="plan-list">
                <li>
                  Rule:{" "}
                  <strong>
                    Buy a 1m close through the 200 EMA. Sell a 1m close through the 5 EMA.
                  </strong>
                </li>
                <li>
                  Contracts: {data.bot?.otmSteps ?? 2}-strike OTM (calls and puts)
                </li>
                <li>
                  Entry filter:{" "}
                  {data.bot?.requireSupertrendAgree
                    ? "Supertrend must agree with the EMA cross"
                    : "EMA cross only"}
                </li>
                <li>
                  Take profit:{" "}
                  {data.bot?.haltAfterTakeProfit
                    ? `${money(data.bot?.takeProfitDollars, 0)} then halt`
                    : data.bot?.useTakeProfit
                      ? `${money(data.bot?.takeProfitDollars, 0)} sells now. Any winning exit is done for the day. Each morning starts at ${data.bot?.startingContracts ?? 2}`
                      : `Any winning exit is done for the day. Each morning starts at ${data.bot?.startingContracts ?? 2}`}
                </li>
                <li>
                  Status:{" "}
                  <strong className={halted || data.bot?.doneForDay ? "down" : "up"}>
                    {halted
                      ? "Profits secured — not trading"
                      : data.bot?.doneForDay
                        ? "Done for the day"
                        : "Armed"}
                  </strong>
                </li>
                <li>
                  Tracked position:{" "}
                  {data.bot?.position
                    ? `${data.bot.position.qty} ${data.bot.position.optionType} ${data.bot.position.symbol}`
                    : "flat"}
                </li>
                <li>Last bar: {data.bot?.lastBarTs || "—"}</li>
                <li>Next open: {formatWhen(data.clock?.nextOpen)}</li>
              </ul>
            </article>
          </section>

          <section className="grid">
            <article className="card">
              <div className="table-head">
                <h3>Daily P/L</h3>
                <p>America/Chicago · realized on the sell</p>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Day</th>
                      <th>Closed</th>
                      <th>W / L</th>
                      <th>Realized</th>
                    </tr>
                  </thead>
                  <tbody>
                    {daily.length === 0 && (
                      <tr>
                        <td colSpan={4}>No closed option trades yet.</td>
                      </tr>
                    )}
                    {daily.map((day) => (
                      <tr key={day.date}>
                        <td>{formatDay(day.date)}</td>
                        <td>{day.closedTrades}</td>
                        <td>
                          {day.wins}W / {day.losses}L
                        </td>
                        <td className={pnlClass(day.realizedPnl)}>{money(day.realizedPnl)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>
          </section>

          <section className="grid">
            <article className="card">
            <div className="table-head">
              <h3>Recent option fills</h3>
              <p>{data.summary?.closedTrades ?? 0} closed · {data.summary?.wins ?? 0}W / {data.summary?.losses ?? 0}L</p>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Side</th>
                    <th>Contract</th>
                    <th>Qty</th>
                    <th>Price</th>
                  </tr>
                </thead>
                <tbody>
                  {fills.length === 0 && (
                    <tr>
                      <td colSpan={5}>No option fills yet on this paper account.</td>
                    </tr>
                  )}
                  {fills.map((f) => (
                    <tr key={f.id}>
                      <td>{formatWhen(f.filledAt)}</td>
                      <td className={f.side === "buy" ? "up" : "down"}>{f.side}</td>
                      <td className="mono">{f.symbol}</td>
                      <td>{Number(f.qty).toFixed(0)}</td>
                      <td>{money(f.price, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            </article>
          </section>
        </>
      )}
    </>
  );
}

export default OptionsDashboard;
