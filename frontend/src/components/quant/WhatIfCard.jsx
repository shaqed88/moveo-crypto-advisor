import { useState } from "react";
import { runStressTest } from "../../api";
import { formatMoney } from "../../format";

const SCENARIOS = [
  ["btc_drop_30", "📉", "BTC −30%"],
  ["rate_hike_shock", "🏦", "Rate-hike shock"],
  ["exchange_collapse", "🏚", "Exchange collapse"],
  ["altcoin_winter", "❄", "Altcoin winter"],
];
const pct = (n) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(2)}%`;
const money = (n) => `${n < 0 ? "−" : n > 0 ? "+" : ""}${formatMoney(Math.abs(n))}`;

/** What-If stress test on the user's saved portfolio. All numbers come from quant.py on the server. */
export default function WhatIfCard() {
  const [active, setActive] = useState(null);
  const [cache, setCache] = useState({}); // scenario -> result, so switching back is instant
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const r = active ? cache[active] : null;

  async function pick(id) {
    setActive(id);
    setError("");
    if (cache[id]) return;
    setLoading(true);
    try {
      const res = await runStressTest(id);
      setCache((c) => ({ ...c, [id]: res }));
    } catch (e) {
      setError(e.message || "Could not run the scenario.");
    } finally {
      setLoading(false);
    }
  }

  const max = r ? Math.max(...r.lines.map((l) => l.before_usd), 1) : 1;

  return (
    <div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {SCENARIOS.map(([id, icon, name]) => (
          <button
            key={id}
            onClick={() => pick(id)}
            aria-pressed={active === id}
            className={`rounded-xl border px-3 py-2.5 text-left text-sm font-semibold transition ${
              active === id ? "border-down/60 bg-down/10 text-white" : "border-line bg-surface-2 text-slate-200 hover:border-line-strong"
            }`}
          >
            {icon} {name}
          </button>
        ))}
      </div>

      {/* fixed min-height: the card does not jump when a result arrives */}
      <div className={`mt-4 min-h-[220px] transition-opacity ${loading ? "opacity-50" : ""}`} aria-live="polite">
        {error && <p className="text-sm text-down">{error}</p>}
        {!r && !error && (
          <p className="pt-16 text-center text-sm text-slate-500">
            {loading ? "Running the scenario…" : "Pick a scenario to see its impact on your portfolio."}
          </p>
        )}
        {r && (
          <>
            <p className="text-[11px] text-slate-500">
              {r.scenario.description} · <span className="text-slate-400">{r.portfolio_source}</span>
            </p>
            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Stat label="Before" value={formatMoney(r.before_usd)} />
              <Stat label="After" value={formatMoney(r.after_usd)} tone={r.delta_usd < 0 ? "down" : "up"} />
              <Stat label="Change" value={`${money(r.delta_usd)} · ${pct(r.delta_pct)}`} tone={r.delta_usd < 0 ? "down" : "up"} />
              <Stat label="Est. max drawdown" value={`−${r.est_max_drawdown_pct.toFixed(1)}%`} tone="down" />
            </div>

            <div className="mt-4 space-y-2 font-mono text-[11px]">
              {r.lines.map((l) => (
                <div key={l.symbol} className="grid grid-cols-[3.5rem_1fr_6.5rem] items-center gap-2">
                  <span className="font-semibold text-slate-200">
                    {l.symbol}
                    {r.worst_hit?.symbol === l.symbol && <span className="ml-1 text-down" title="Worst hit">▼</span>}
                  </span>
                  <div className="relative h-3 rounded bg-surface-2">
                    <div className="absolute inset-y-0 left-0 rounded bg-slate-600/60" style={{ width: `${(l.before_usd / max) * 100}%` }} />
                    <div
                      className={`absolute inset-y-0 left-0 rounded ${l.shock_pct < 0 ? "bg-down/80" : "bg-up/80"}`}
                      style={{ width: `${(l.after_usd / max) * 100}%`, transition: "width .6s ease-out" }}
                    />
                  </div>
                  <span className={`text-right ${l.shock_pct < 0 ? "text-down" : "text-slate-400"}`}>
                    {l.shock_pct === 0 ? "holds $1" : `${l.shock_pct}% · ${money(l.delta_usd)}`}
                  </span>
                </div>
              ))}
            </div>
            <p className="mt-3 text-[10px] leading-relaxed text-slate-500">
              {r.assumptions} Grey = before, colour = after. ⚠️ {r.disclaimer}
            </p>
          </>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, tone }) {
  const color = tone === "down" ? "text-down" : tone === "up" ? "text-up" : "text-white";
  return (
    <div className="rounded-lg border border-line bg-surface-2 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`mt-0.5 font-mono text-sm font-semibold ${color}`}>{value}</div>
    </div>
  );
}
