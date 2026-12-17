import { useEffect, useRef, useState } from "react";
import { formatMoney } from "../../format";

const ICON = { crypto_winter: "❄", rates_spike: "🏦", bull_breakout: "🚀" };
const label = (s) => `${s.name} ${s.btc_shock_pct > 0 ? "+" : ""}${s.btc_shock_pct}%`;

/** Animate a number from its previous value to `target` (ease-out, ~0.8 s). */
function useCountUp(target, duration = 800) {
  const [value, setValue] = useState(target);
  const from = useRef(target);
  useEffect(() => {
    const start = performance.now();
    const a = from.current;
    let raf;
    const tick = (now) => {
      const t = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3);
      setValue(a + (target - a) * eased);
      if (t < 1) raf = requestAnimationFrame(tick);
      else from.current = target;
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      from.current = target;
    };
  }, [target, duration]);
  return value;
}

/** 1-click macro shocks with an animated projected value (Portfolio Simulator). */
export default function StressTest({ stress }) {
  const [active, setActive] = useState(null);
  const base = stress.portfolio_value_usd;
  const sc = stress.scenarios.find((s) => s.id === active);
  const target = sc ? sc.value_after_usd : base;
  const shown = useCountUp(target);
  const pct = sc ? sc.impact_pct : 0;
  const barMax = base * 1.6; // room for the +60% alt rally

  return (
    <div>
      <div className="grid gap-2 sm:grid-cols-3">
        {stress.scenarios.map((s) => {
          const on = s.id === active;
          const bad = s.impact_usd < 0;
          return (
            <button
              key={s.id}
              onClick={() => setActive(on ? null : s.id)}
              aria-pressed={on}
              className={`rounded-xl border px-3 py-2.5 text-left transition ${
                on ? (bad ? "border-down/60 bg-down/10" : "border-up/60 bg-up/10") : "border-line bg-surface-2 hover:border-line-strong"
              }`}
            >
              <div className="text-sm font-semibold text-white">
                {ICON[s.id]} {label(s)}
              </div>
              <div className="text-[11px] text-slate-500">
                BTC {s.btc_shock_pct > 0 ? "+" : ""}
                {s.btc_shock_pct}% · alts {s.alts_shock_pct > 0 ? "+" : ""}
                {s.alts_shock_pct}%
              </div>
            </button>
          );
        })}
      </div>

      <div className="mt-4 rounded-xl border border-line bg-surface-2 p-4">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <div className="text-[11px] text-slate-500">{sc ? `Projected value · ${sc.name}` : "Portfolio value today"}</div>
            <div className={`num font-mono text-3xl font-semibold ${!sc ? "text-white" : pct < 0 ? "text-down" : "text-up"}`}>
              {formatMoney(shown)}
            </div>
          </div>
          {sc && (
            <div className={`num font-mono text-sm font-semibold ${pct < 0 ? "text-down" : "text-up"}`}>
              {sc.impact_usd >= 0 ? "+" : "−"}
              {formatMoney(Math.abs(sc.impact_usd))} ({pct > 0 ? "+" : ""}
              {pct.toFixed(1)}%)
            </div>
          )}
        </div>
        <div className="relative mt-3 h-2.5 overflow-hidden rounded-full bg-white/5">
          <div
            className={`h-full rounded-full ${!sc ? "bg-accent" : pct < 0 ? "bg-down" : "bg-up"}`}
            style={{ width: `${Math.min((shown / barMax) * 100, 100)}%` }}
          />
          <div className="absolute top-0 h-full w-0.5 bg-white/60" style={{ left: `${(base / barMax) * 100}%` }} title="Today" />
        </div>
        {sc ? (
          <>
            <p className="mt-3 text-xs text-slate-400">{sc.description}</p>
            <div className="table-wrap mt-3">
              <table className="w-full text-xs">
                <thead className="text-[10px] text-slate-500 uppercase">
                  <tr>
                    <th className="py-1 text-left font-medium">Asset</th>
                    <th className="py-1 text-right font-medium">Today</th>
                    <th className="py-1 text-right font-medium">Shock</th>
                    <th className="py-1 text-right font-medium">After</th>
                  </tr>
                </thead>
                <tbody className="num font-mono">
                  {sc.lines.map((l) => (
                    <tr key={l.symbol} className="border-t border-line">
                      <td className="py-1.5 font-sans font-medium text-slate-200">{l.symbol}</td>
                      <td className="py-1.5 text-right text-slate-400">{formatMoney(l.before_usd)}</td>
                      <td className={`py-1.5 text-right ${l.shock_pct < 0 ? "text-down" : l.shock_pct > 0 ? "text-up" : "text-slate-500"}`}>
                        {l.shock_pct > 0 ? "+" : ""}
                        {l.shock_pct}%
                      </td>
                      <td className="py-1.5 text-right text-white">{formatMoney(l.after_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="mt-3 text-xs text-slate-500">Pick a scenario to see the exact dollar impact on each holding.</p>
        )}
      </div>
      <p className="mt-2 text-[10px] text-slate-600">{stress.note}</p>
    </div>
  );
}

/** All three scenarios side by side, for inside a chat answer. */
export function StressWidget({ stress }) {
  return (
    <div className="card mb-4 overflow-hidden">
      <div className="border-b border-line px-4 py-3 text-[11px] tracking-wide text-slate-500 uppercase">
        Stress test · {formatMoney(stress.portfolio_value_usd)} · <span className="capitalize">{stress.risk_tolerance}</span> risk
      </div>
      <div className="grid divide-line sm:grid-cols-3 sm:divide-x">
        {stress.scenarios.map((s) => (
          <div key={s.id} className="border-b border-line p-4 sm:border-b-0">
            <div className="text-xs font-semibold text-white">
              {ICON[s.id]} {s.name}
            </div>
            <div className="text-[10px] text-slate-500">
              BTC {s.btc_shock_pct > 0 ? "+" : ""}
              {s.btc_shock_pct}% · alts {s.alts_shock_pct > 0 ? "+" : ""}
              {s.alts_shock_pct}%
            </div>
            <div className={`num mt-2 font-mono text-lg font-semibold ${s.impact_usd < 0 ? "text-down" : "text-up"}`}>
              {s.impact_usd >= 0 ? "+" : "−"}
              {formatMoney(Math.abs(s.impact_usd))}
            </div>
            <div className="num text-[11px] text-slate-400">→ {formatMoney(s.value_after_usd)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
