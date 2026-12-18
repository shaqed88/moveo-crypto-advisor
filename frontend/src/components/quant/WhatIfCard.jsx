import { t } from "../../i18n.jsx";
import { useState } from "react";
import { runStressTest } from "../../api";
import { formatMoney } from "../../format";
import Icon from "../Icon";

const SCENARIOS = [
  ["btc_drop_30", "chart", "BTC −30%"],
  ["rate_hike_shock", "scale", "Rate-hike shock"],
  ["exchange_collapse", "shield", "Exchange collapse"],
  ["altcoin_winter", "activity", "Altcoin winter"],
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
      setError(e.message || t("Could not run the scenario."));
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
            className={`flex items-center gap-2 rounded-lg border px-3 py-2.5 text-start text-[13px] font-medium transition-colors ${
              active === id ? "border-down/60 bg-down/10 text-white" : "border-line bg-surface-2 text-slate-300 hover:border-line-strong hover:text-white"
            }`}
          >
            <Icon name={icon} className={`h-4 w-4 shrink-0 ${active === id ? "text-red-300" : "text-slate-500"}`} /> {t(name)}
          </button>
        ))}
      </div>

      {/* fixed min-height: the card does not jump when a result arrives */}
      <div className={`mt-4 min-h-[340px] sm:min-h-[300px] transition-opacity ${loading ? "opacity-50" : ""}`} aria-live="polite">
        {error && <p className="text-sm text-down">{error}</p>}
        {!r && !error && (
          <p className="pt-28 text-center text-sm text-slate-500">
            {loading ? t("Running the scenario…") : t("Pick a scenario to see its impact on your portfolio.")}
          </p>
        )}
        {r && (
          <>
            <p className="text-xs text-slate-400">
              {t(r.scenario.description)} · {t(r.portfolio_source).replace("Your saved portfolio", t("Your saved portfolio"))}
            </p>
            <div className="mt-3 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-[1fr_1fr_1.2fr_1fr]">
              <Stat label={t("Before")} value={formatMoney(r.before_usd)} />
              <Stat label={t("After")} value={formatMoney(r.after_usd)} />
              <Stat label={t("Change")} value={pct(r.delta_pct)} sub={money(r.delta_usd)} tone={r.delta_usd < 0 ? "down" : "up"} />
              <Stat label={t("Est. max drawdown")} value={`−${r.est_max_drawdown_pct.toFixed(1)}%`} />
            </div>

            <ul className="mt-4 divide-y divide-line font-mono text-xs">
              {r.lines.map((l) => (
                <li key={l.symbol} className="grid grid-cols-[3.25rem_minmax(0,1fr)_auto] items-center gap-3 py-2">
                  <span className="font-semibold text-white">{l.symbol}</span>
                  <span dir="ltr" className="relative h-2 overflow-hidden rounded-sm bg-white/5" aria-hidden="true">
                    <span className="absolute inset-y-0 left-0 bg-down/35" style={{ width: `${(l.before_usd / max) * 100}%` }} />
                    <span className="absolute inset-y-0 left-0 bg-slate-300" style={{ width: `${(l.after_usd / max) * 100}%`, transition: "width .5s ease-out" }} />
                  </span>
                  <span className="text-end">
                    <span className={l.shock_pct < 0 ? "text-red-300" : "text-slate-400"}>
                      {l.shock_pct === 0 ? t("holds $1") : `${pct(l.shock_pct)} · ${money(l.delta_usd)}`}
                    </span>
                    {r.worst_hit?.symbol === l.symbol && <span className="block text-[10px] text-slate-500">{t("worst hit")}</span>}
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
              {t(r.assumptions)} {t("Light bar: what is left. Red bar: what was lost.")} {t(r.disclaimer)}
            </p>
          </>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, sub, tone }) {
  const color = tone === "down" ? "text-red-300" : tone === "up" ? "text-up" : "text-white";
  return (
    <div className="min-w-0 bg-surface-2 px-3 py-2.5">
      <div className="text-[11px] text-slate-500">{label}</div>
      <div className={`mt-1 truncate font-mono text-base font-semibold ${color}`}>{value}</div>
      {sub && <div className={`truncate font-mono text-[11px] ${color}`}>{sub}</div>}
    </div>
  );
}
