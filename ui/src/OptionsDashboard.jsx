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
          Live Alpaca paper positions and P/L for the 200 EMA / Supertrend options bot.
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
                    {data.bot?.firstCrossOnly === false
                      ? "EMA crosses 8:30 CT–close; reverse if losing"
                      : "First EMA at 8:30 CT; reverse if losing on the opposite cross"}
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
                  {data.bot?.useTakeProfit
                    ? data.bot?.haltAfterTakeProfit
                      ? `${money(data.bot?.takeProfitDollars, 0)} then halt`
                      : `${money(data.bot?.takeProfitDollars, 0)} then size back to 1`
                    : "off — Supertrend exit, reverse if losing"}
                </li>
                <li>
                  Status:{" "}
                  <strong className={halted ? "down" : "up"}>
                    {halted ? "Profits secured — not trading" : "Armed"}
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
