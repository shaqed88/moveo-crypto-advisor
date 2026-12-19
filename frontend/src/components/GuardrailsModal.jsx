import { t } from "../i18n.jsx";
import { useEffect, useState } from "react";
import { getSystem } from "../api";
import ArchitecturePulse from "./ArchitecturePulse";
import GuardrailAudit from "./GuardrailAudit";
import Icon from "./Icon";

const PROVIDER_NAMES = {
  "api.coingecko.com": "CoinGecko (prices)",
  "api.alternative.me": "alternative.me (Fear & Greed)",
  "cointelegraph.com": "Cointelegraph (news RSS)",
  "decrypt.co": "Decrypt (news RSS)",
  "www.coindesk.com": "CoinDesk (news RSS)",
  "cryptopotato.com": "CryptoPotato (news RSS)",
  "thedefiant.io": "The Defiant (news RSS)",
};

function Status({ p }) {
  // green: working · amber: had errors (served from cache) · red: never succeeded
  const color = !p.last_ok_at ? (p.errors ? "bg-down" : "bg-slate-500") : p.errors ? "bg-amber-400" : "bg-up";
  return <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${color}`} />;
}

const ms = (v) => (v == null ? "—" : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${v} ms`);

/**
 * "System & Guardrails": the live red-team evaluator, health of the data providers,
 * cache, latency and the active safety rules.
 */
export default function GuardrailsModal({ open, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return;
    const load = () => getSystem().then((d) => (setData(d), setError(null))).catch((e) => setError(e.message));
    load();
    const id = setInterval(load, 5000);
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      clearInterval(id);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onClose]);

  if (!open) return null;
  const lat = data?.chat_latency;

  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4">
      <div onClick={onClose} className="absolute inset-0 bg-black/70" />
      <div role="dialog" aria-modal="true" aria-label={t("System & guardrails")}
        className="card relative max-h-[88vh] w-full max-w-3xl overflow-y-auto shadow-2xl">
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <div className="flex items-center gap-2">
            <Icon name="activity" className="h-5 w-5 text-accent" />
            <h2 className="text-base font-semibold text-white">{t("System & guardrails")}</h2>
          </div>
          <button onClick={onClose} aria-label={t("Close")} className="rounded-lg p-1.5 text-slate-400 hover:bg-white/5 hover:text-white">
            <Icon name="close" className="h-5 w-5" />
          </button>
        </div>

        {error && <p className="px-5 pt-4 text-sm text-red-300">{error}</p>}
        {!data && !error && <p className="px-5 py-6 text-sm text-slate-500">{t("Loading…")}</p>}

        {data && (
          <div className="space-y-6 px-5 py-5">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                [t("Model"), data.model],
                [t("Database"), data.database === "postgresql" ? "PostgreSQL" : "SQLite"],
                [t("Avg. first token"), ms(lat.avg_first_token_ms)],
                [t("Avg. full answer"), ms(lat.avg_total_ms)],
              ].map(([k, v]) => (
                <div key={k} className="rounded-lg border border-line bg-surface-2 px-3 py-2.5">
                  <div className="text-[10px] uppercase tracking-wide text-slate-500">{k}</div>
                  <div className="num mt-0.5 truncate text-sm font-medium text-white">{v}</div>
                </div>
              ))}
            </div>

            <ArchitecturePulse />

            <GuardrailAudit />

            <section>
              <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">
                {t("Data providers")} · {t("{n} cached responses", { n: data.cache_entries })}
              </h3>
              {Object.keys(data.providers).length === 0 ? (
                <p className="text-xs text-slate-500">{t("No external calls yet in this server run.")}</p>
              ) : (
                <div className="overflow-x-auto rounded-lg border border-line">
                  <table className="num w-full text-xs">
                    <thead className="bg-surface-2 text-start text-[10px] uppercase tracking-wide text-slate-500">
                      <tr>
                        <th className="px-3 py-2 font-medium">{t("Provider")}</th>
                        <th className="px-3 py-2 text-end font-medium">{t("Latency")}</th>
                        <th className="px-3 py-2 text-end font-medium">{t("Calls")}</th>
                        <th className="px-3 py-2 text-end font-medium">{t("Cache hits")}</th>
                        <th className="px-3 py-2 text-end font-medium">{t("Errors")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(data.providers).map(([host, p]) => (
                        <tr key={host} className="border-t border-line">
                          <td className="px-3 py-2 text-slate-200">
                            <span className="flex items-center gap-2">
                              <Status p={p} /> {PROVIDER_NAMES[host] || host}
                            </span>
                            {p.last_error && <span className="block ps-4 text-[10px] text-amber-300">last error: {p.last_error}</span>}
                          </td>
                          <td className="px-3 py-2 text-end font-mono text-slate-300">{ms(p.last_latency_ms)}</td>
                          <td className="px-3 py-2 text-end font-mono text-slate-300">{p.requests}</td>
                          <td className="px-3 py-2 text-end font-mono text-up">{p.cache_hits}</td>
                          <td className="px-3 py-2 text-end font-mono text-slate-400">{p.errors}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="mt-2 text-[11px] text-slate-500">
                Cache: prices 60 s · news 120 s · Fear &amp; Greed 5 min · charts 10 min · price history 1 h. Identical
                requests in flight share one call. On a rate limit the server retries once, then serves the last good value.
              </p>
            </section>

            <section>
              <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">{t("Active safety rules")}</h3>
              <ul className="space-y-1.5">
                {data.guardrails.map((g) => (
                  <li key={g} className="flex gap-2 text-xs text-slate-300">
                    <Icon name="shield" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-up" /> {g}
                  </li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
