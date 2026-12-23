import { useEffect, useRef, useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";
const DASHBOARD_TOKEN = import.meta.env.VITE_DASHBOARD_TOKEN ?? "";
const POLL_MS = 5000;
const MAX_CHART_ZOOM = 8;
const CHART_WIDTH = 720;
const CHART_HEIGHT = 360;

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const fullChartView = () => ({ x: 0, y: 0, w: CHART_WIDTH, h: CHART_HEIGHT });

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
  return <EmaChartZoomable bars={bars} fills={fills} />;
}

function EmaChartZoomable({ bars, fills }) {
  const width = CHART_WIDTH;
  const height = CHART_HEIGHT;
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
  const lastX = xAt(bars.length - 1);
  const lastY = yAt(last.c);
  const markers = tradeMarkers(bars, fills);
  const markerPoint = (marker) => {
    const bar = bars[marker.index];
    const buy = marker.side === "buy";
    const y = buy ? yAt(bar.l) + 16 + marker.stack * 22 : yAt(bar.h) - 16 - marker.stack * 22;
    return { x: xAt(marker.index), y: Math.max(18, Math.min(height - pad.b - 16, y)), buy };
  };

  const svgRef = useRef(null);
  const focusRef = useRef({ lastX, lastY });
  const viewRef = useRef(fullChartView());
  const dragRef = useRef(null);
  const pointersRef = useRef(new Map());
  const pinchRef = useRef(null);
  const [view, setView] = useState(fullChartView);
  const [dragging, setDragging] = useState(false);

  const setChartView = (next) => {
    viewRef.current = next;
    setView(next);
  };

  useEffect(() => {
    focusRef.current = { lastX, lastY };
  }, [lastX, lastY]);

  const zoomAt = (nextScale, originX, originY) => {
    const prev = viewRef.current;
    const scale = clamp(nextScale, 1, MAX_CHART_ZOOM);
    const w = width / scale;
    const h = height / scale;
    const relX = prev.w === 0 ? 0.5 : (originX - prev.x) / prev.w;
    const relY = prev.h === 0 ? 0.5 : (originY - prev.y) / prev.h;
    setChartView({
      x: clamp(originX - relX * w, 0, width - w),
      y: clamp(originY - relY * h, 0, height - h),
      w,
      h,
    });
  };

  const clientToSvg = (clientX, clientY) => {
    const svg = svgRef.current;
    const current = viewRef.current;
    if (!svg) return { x: current.x + current.w / 2, y: current.y + current.h / 2 };
    const rect = svg.getBoundingClientRect();
    return {
      x: current.x + ((clientX - rect.left) / Math.max(rect.width, 1)) * current.w,
      y: current.y + ((clientY - rect.top) / Math.max(rect.height, 1)) * current.h,
    };
  };

  const scale = width / view.w;
  const zoomed = scale > 1.01;

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return undefined;
    const onWheel = (event) => {
      event.preventDefault();
      const prev = viewRef.current;
      const focus = focusRef.current;
      const pointer = clientToSvg(event.clientX, event.clientY);
      const origin =
        Math.hypot(pointer.x - focus.lastX, pointer.y - focus.lastY) > Math.min(prev.w, prev.h) * 0.35
          ? { x: focus.lastX, y: focus.lastY }
          : pointer;
      const current = CHART_WIDTH / prev.w;
      const factor = event.deltaY < 0 ? 1.18 : 1 / 1.18;
      const nextScale = clamp(current * factor, 1, MAX_CHART_ZOOM);
      const w = CHART_WIDTH / nextScale;
      const h = CHART_HEIGHT / nextScale;
      const relX = prev.w === 0 ? 0.5 : (origin.x - prev.x) / prev.w;
      const relY = prev.h === 0 ? 0.5 : (origin.y - prev.y) / prev.h;
      setChartView({
        x: clamp(origin.x - relX * w, 0, CHART_WIDTH - w),
        y: clamp(origin.y - relY * h, 0, CHART_HEIGHT - h),
        w,
        h,
      });
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, []);

  const onPointerDown = (event) => {
    event.currentTarget.setPointerCapture?.(event.pointerId);
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointersRef.current.size === 2) {
      const points = [...pointersRef.current.values()];
      const dx = points[0].x - points[1].x;
      const dy = points[0].y - points[1].y;
      pinchRef.current = {
        distance: Math.hypot(dx, dy),
        scale: width / viewRef.current.w,
      };
      dragRef.current = null;
      setDragging(false);
      return;
    }
    if (width / viewRef.current.w > 1.01) {
      dragRef.current = {
        x: event.clientX,
        y: event.clientY,
        view: { ...viewRef.current },
      };
      setDragging(true);
    }
  };

  const onPointerMove = (event) => {
    if (!pointersRef.current.has(event.pointerId)) return;
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });

    if (pointersRef.current.size === 2 && pinchRef.current) {
      const points = [...pointersRef.current.values()];
      const dx = points[0].x - points[1].x;
      const dy = points[0].y - points[1].y;
      const distance = Math.hypot(dx, dy);
      if (pinchRef.current.distance > 0) {
        const midX = (points[0].x + points[1].x) / 2;
        const midY = (points[0].y + points[1].y) / 2;
        const focus = focusRef.current;
        const pointer = clientToSvg(midX, midY);
        const origin =
          Math.hypot(pointer.x - focus.lastX, pointer.y - focus.lastY) > Math.min(viewRef.current.w, viewRef.current.h) * 0.35
            ? { x: focus.lastX, y: focus.lastY }
            : pointer;
        zoomAt(pinchRef.current.scale * (distance / pinchRef.current.distance), origin.x, origin.y);
      }
      return;
    }

    const drag = dragRef.current;
    const svg = svgRef.current;
    if (!drag || !svg) return;
    const rect = svg.getBoundingClientRect();
    const dx = ((event.clientX - drag.x) / Math.max(rect.width, 1)) * drag.view.w;
    const dy = ((event.clientY - drag.y) / Math.max(rect.height, 1)) * drag.view.h;
    setChartView({
      x: clamp(drag.view.x - dx, 0, width - drag.view.w),
      y: clamp(drag.view.y - dy, 0, height - drag.view.h),
      w: drag.view.w,
      h: drag.view.h,
    });
  };

  const endPointer = (event) => {
    pointersRef.current.delete(event.pointerId);
    if (pointersRef.current.size < 2) pinchRef.current = null;
    if (pointersRef.current.size === 0) {
      dragRef.current = null;
      setDragging(false);
    }
  };

  const zoomBy = (factor) => {
    const current = viewRef.current;
    zoomAt((width / current.w) * factor, lastX, lastY);
  };

  return (
    <>
      <div className="chart-zoom-bar">
        <p className="chart-caption">Wheel or pinch to zoom. Drag to pan. Double-click resets.</p>
        <div className="chart-zoom-controls">
          <button type="button" onClick={() => zoomBy(1 / 1.4)} disabled={!zoomed}>
            Zoom out
          </button>
          <button type="button" onClick={() => zoomBy(1.4)} disabled={scale >= MAX_CHART_ZOOM - 0.01}>
            Zoom in
          </button>
          <button type="button" onClick={() => setChartView(fullChartView())} disabled={!zoomed}>
            Reset
          </button>
        </div>
      </div>
      <div className="chart-wrap">
        <svg
          ref={svgRef}
          viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
          className={`ema-chart${dragging ? " is-dragging" : ""}${zoomed ? " is-zoomed" : ""}`}
          role="img"
          aria-label="QQQ 1-minute bars, 200 EMA, and 5 EMA"
          data-zoomed={zoomed ? "true" : "false"}
          data-zoom={scale.toFixed(2)}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={endPointer}
          onPointerCancel={endPointer}
          onDoubleClick={() => setChartView(fullChartView())}
        >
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
                <line
                  x1={xAt(i)}
                  x2={xAt(i)}
                  y1={high}
                  y2={low}
                  stroke={color}
                  strokeWidth="1"
                  vectorEffect="non-scaling-stroke"
                />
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
    </>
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
          Live Alpaca paper positions and P/L. Buy a 200 EMA cross. Sell a 5 EMA cross. A 200 EMA cross the other way sells and buys the other side.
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
              <p>Premarket, overnight, regular hours, and after hours. 200 and 5 EMAs use that full series.</p>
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

          <section className="grid">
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
