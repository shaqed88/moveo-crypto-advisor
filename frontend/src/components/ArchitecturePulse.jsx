import { t } from "../i18n.jsx";
import { useCallback, useEffect, useState } from "react";
import Icon from "./Icon";
import Tag from "./Tag";
import { getPriceProbe, getPulse, startDrill429, stopDrill429 } from "../api";

const DOT = { ok: "bg-up", degraded: "live-dot bg-amber-400", down: "bg-down", idle: "bg-slate-500" };
const TEXT = { ok: "text-up", degraded: "text-amber-300", down: "text-red-300", idle: "text-slate-400" };
const WORD = { ok: "Operational", degraded: "Degraded", down: "Down", idle: "Idle" }; // shown through t()
const NAME = {
  cloudflare_proxy: "Cloudflare proxy", render_api: "Render API", database: "Database",
  coingecko_cache: "CoinGecko", news_feeds: "News feeds", llm_router: "LLM router",
};
const age = (s) => (s == null ? "empty" : s < 120 ? `${s}s old` : `${Math.round(s / 60)}m old`);

/** The cache / freshness line of a node, where the component has one. */
function state(c) {
  if (c.id === "coingecko_cache") return ["Cache", `${c.cache_entries ?? 0} entries, BTC ${age(c.btc_cache_age_s)}`];
  if (c.id === "database") return ["Checked", c.checked_at ? new Date(c.checked_at).toLocaleTimeString("en-GB") : "not yet"];
  if (c.id === "news_feeds") {
    const feeds = Object.values(c.sources || {});
    return ["Feeds", feeds.length ? `${feeds.filter(Boolean).length} of ${feeds.length} up` : "not fetched yet"];
  }
  if (c.id === "llm_router") return ["Quota", c.free_quota?.free_model_daily_requests?.remaining != null ? `${c.free_quota.free_model_daily_requests.remaining} left today` : "unknown"];
  return null;
}

function Node({ c, linked = false }) {
  const row = state(c);
  return (
    <li className="relative min-w-0 bg-obsidian p-3.5" title={c.detail}>
      {linked && (
        <span aria-hidden="true" className="absolute -right-[11px] top-1/2 z-10 hidden h-5 w-5 -translate-y-1/2 place-items-center rounded-full border border-line-strong bg-surface text-slate-400 sm:grid">
          <Icon name="arrow" className="h-3 w-3" />
        </span>
      )}
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-[13px] font-medium text-white">{NAME[c.id] || c.label}</span>
        <span className={`flex shrink-0 items-center gap-1.5 text-[11px] ${TEXT[c.status] || TEXT.idle}`}>
          <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${DOT[c.status] || DOT.idle}`} />
          {t(WORD[c.status] || c.status)}
        </span>
      </div>
      <p className="mt-2 font-mono text-lg leading-6 text-white">
        {c.latency_ms != null ? <>{c.latency_ms}<span className="ms-1 text-[11px] text-slate-500">ms</span></> : <span className="text-slate-500">no timing</span>}
      </p>
      <p className="mt-1.5 truncate font-mono text-[11px] text-slate-400">
        {row ? <><span className="text-slate-500">{row[0]}</span> {row[1]}</> : c.detail}
      </p>
    </li>
  );
}

/** Live Architecture Pulse: one request to /api/system/pulse, plus the browser's own round trip. */
export default function ArchitecturePulse() {
  const [pulse, setPulse] = useState(null);
  const [probe, setProbe] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async (checkDb = false) => {
    try {
      const [p, pr] = await Promise.all([getPulse(checkDb), getPriceProbe().catch((e) => ({ error: e.message }))]);
      setPulse(p);
      setProbe(pr);
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const sim = pulse?.simulation;
  useEffect(() => {
    if (!sim?.active) return;
    const t = setInterval(() => refresh(), 5000); // watch the drill expire by itself
    return () => clearInterval(t);
  }, [sim?.active, refresh]);

  const drill = async (on) => {
    setBusy(true);
    try {
      await (on ? startDrill429() : stopDrill429());
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const byId = Object.fromEntries((pulse?.components || []).map((c) => [c.id, c]));
  const proxy = byId.cloudflare_proxy && {
    ...byId.cloudflare_proxy,
    latency_ms: pulse.upstream_ms != null ? Math.max(pulse.rtt_ms - pulse.upstream_ms, 0) : null,
    detail: pulse.upstream_ms != null
      ? `edge ${pulse.edge || "?"} · round trip ${pulse.rtt_ms} ms, Render ${pulse.upstream_ms} ms`
      : byId.cloudflare_proxy.detail,
  };

  const nodes = [proxy, byId.render_api, byId.database, byId.coingecko_cache, byId.news_feeds, byId.llm_router].filter(Boolean);
  const troubled = nodes.filter((n) => n.status === "degraded" || n.status === "down").length;
  const BTN = "rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50";

  return (
    <section className="overflow-hidden rounded-xl border border-line-strong">
      <header className="flex flex-wrap items-center justify-between gap-3 bg-surface-2 px-3.5 py-3">
        <div>
          <h3 className="text-sm font-semibold text-white">{t("Live system check")}</h3>
          <p className={`mt-0.5 text-xs ${troubled ? "text-amber-300" : "text-slate-400"}`}>
            {!pulse ? t("Checking components") : troubled ? t("{n} of {total} need attention", { n: troubled, total: nodes.length }) : t("No problems detected")}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button onClick={() => refresh()} className={`${BTN} border-line text-slate-300 hover:border-line-strong hover:text-white`}>{t("Refresh")}</button>
          <button onClick={() => refresh(true)} title={t("Runs SELECT 1: wakes Neon if it is asleep")}
            className={`${BTN} border-line text-slate-300 hover:border-line-strong hover:text-white`}>{t("Check DB")}</button>
          {sim?.active ? (
            <button onClick={() => drill(false)} disabled={busy} className={`${BTN} border-up/40 text-up hover:bg-up/10`}>Reset now</button>
          ) : (
            <button onClick={() => drill(true)} disabled={busy} className={`${BTN} border-amber-400/40 text-amber-200 hover:bg-amber-400/10`}>
              Simulate CoinGecko 429
            </button>
          )}
        </div>
      </header>

      {error && <p role="alert" className="border-t border-line px-3.5 py-2 text-xs text-red-300">{error}</p>}
      <ul className="grid grid-cols-1 gap-px border-y border-line bg-line sm:grid-cols-3">
        {pulse
          ? nodes.map((c, i) => <Node key={c.id} c={c} linked={i < 2} />)
          : Array.from({ length: 6 }, (_, i) => <li key={i} className="h-[103px] animate-pulse bg-obsidian" />)}
      </ul>

      {sim?.active && (
        <div className="border-b border-amber-400/30 bg-amber-400/[0.07] px-3.5 py-3 text-xs leading-relaxed text-amber-100" role="status">
          <b className="font-semibold">Drill running, {Math.ceil(sim.seconds_left)}s left.</b> Every CoinGecko call now gets
          <span className="font-mono"> 429 Too Many Requests</span>. The app serves the last cached price, marked stale, or says
          the data is unavailable. It never invents a number.
        </div>
      )}

      <div className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1.5 bg-surface-2 px-3.5 py-2.5 font-mono text-xs">
        <span className="text-slate-500">Price probe</span>
        {probe?.error && <span className="text-red-300">{probe.error}</span>}
        {probe && !probe.error && (
          <>
            <span className="text-white">BTC ${probe.price_usd?.toLocaleString("en-US")}</span>
            <Tag tone={probe.stale ? "warn" : "up"} dot>{probe.stale ? `Stale cache, ${probe.cache_age_s}s old` : "Live"}</Tag>
          </>
        )}
      </div>
    </section>
  );
}
