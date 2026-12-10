import { useEffect, useMemo, useState } from "react";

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
  const signals = useMemo(
    () => (data?.signals ?? []).filter((s) => s.event).slice(0, 12),
    [data?.signals],
  );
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
            <article className="card stat">
              <p>Account day P/L</p>
              <h2 className={pnlClass(data.account?.dailyPnl)}>{money(data.account?.dailyPnl)}</h2>
            </article>
          </section>

          <section className="grid stats">
            <article className="card stat">
              <p>Equity</p>
              <h2>{money(data.account?.equity)}</h2>
            </article>
            <article className="card stat">
              <p>Cash</p>
              <h2>{money(data.account?.cash)}</h2>
            </article>
            <article className="card stat">
              <p>Options buying power</p>
              <h2>{money(data.account?.optionsBuyingPower)}</h2>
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
                        <td colSpan={8}>No open options. Waiting for a 1m EMA cross above 200.</td>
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
                <li>Martingale size: <strong>{data.bot?.size}</strong> / max {data.bot?.maxContracts}</li>
                <li>Take profit: {money(data.bot?.takeProfitDollars, 0)} then halt</li>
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

          <section className="grid split">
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

            <article className="card">
              <h3>Latest signals</h3>
              <ul className="signal-list">
                {signals.length === 0 && <li>No bot log yet. Run <code>python -m options_bot</code>.</li>}
                {signals.map((s, i) => (
                  <li key={`${s.ts || i}-${s.event}`}>
                    <span className="mono">{s.event}</span>
                    {s.action ? ` · ${s.action}` : ""}
                    {s.reason ? ` — ${s.reason}` : s.message ? ` — ${s.message}` : ""}
                  </li>
                ))}
              </ul>
            </article>
          </section>
        </>
      )}
    </>
  );
}

export default OptionsDashboard;
