import { useCallback, useEffect, useState } from "react";
import { getPriceProbe, getPulse, startDrill429, stopDrill429 } from "../api";

const DOT = { ok: "bg-up", degraded: "bg-amber-400", down: "bg-down", idle: "bg-slate-500" };
const TEXT = { ok: "text-up", degraded: "text-amber-300", down: "text-down", idle: "text-slate-400" };
const ICON = { cloudflare_proxy: "☁", render_api: "⚙", database: "🗄", coingecko_cache: "₿", news_feeds: "📰", llm_router: "🧠" };

function Node({ c }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-[#05070c] px-3 py-2 font-mono" title={c.detail}>
      <div className="flex items-center gap-2">
        <span className={`h-2 w-2 shrink-0 rounded-full ${DOT[c.status] || DOT.idle} ${c.status === "degraded" ? "animate-pulse" : ""}`} />
        <span className="truncate text-[11px] text-slate-200">{ICON[c.id]} {c.label}</span>
      </div>
      <div className="mt-1 flex items-baseline justify-between gap-2 text-[10px]">
        <span className={`uppercase ${TEXT[c.status] || TEXT.idle}`}>{c.status}</span>
        <span className="text-slate-400">{c.latency_ms != null ? `${c.latency_ms} ms` : "—"}</span>
      </div>
      <p className="mt-1 line-clamp-2 text-[10px] leading-snug text-slate-500">{c.detail}</p>
    </div>
  );
}

const Arrow = () => <div className="hidden select-none text-center font-mono text-xs text-slate-600 sm:block">──▶</div>;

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

  return (
    <section>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">Live architecture pulse</h3>
        <div className="flex flex-wrap gap-1.5">
          <button onClick={() => refresh()} className="rounded-md border border-line px-2 py-1 text-[11px] text-slate-300 hover:text-white">↻ Refresh</button>
          <button onClick={() => refresh(true)} title="Runs SELECT 1: wakes Neon if it is asleep"
            className="rounded-md border border-line px-2 py-1 text-[11px] text-slate-300 hover:text-white">Check DB</button>
          {sim?.active ? (
            <button onClick={() => drill(false)} disabled={busy}
              className="rounded-md border border-up/40 bg-up/10 px-2 py-1 text-[11px] text-up hover:bg-up/20">Reset now</button>
          ) : (
            <button onClick={() => drill(true)} disabled={busy}
              className="rounded-md border border-amber-400/40 bg-amber-400/10 px-2 py-1 text-[11px] text-amber-200 hover:bg-amber-400/20">
              ⚡ Simulate CoinGecko 429
            </button>
          )}
        </div>
      </div>

      {error && <p className="mb-2 text-xs text-red-300">{error}</p>}
      {/* fixed min-height: no layout jump while the first pulse loads */}
      <div className="min-h-[150px]">
        {pulse && (
          <div className="space-y-2">
            <div className="grid grid-cols-1 items-center gap-2 sm:grid-cols-[1fr_auto_1fr_auto_1fr]">
              <Node c={proxy} />
              <Arrow />
              <Node c={byId.render_api} />
              <Arrow />
              <Node c={byId.database} />
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <Node c={byId.coingecko_cache} />
              <Node c={byId.news_feeds} />
              <Node c={byId.llm_router} />
            </div>
          </div>
        )}
      </div>

      {sim?.active && (
        <div className="mt-3 rounded-lg border border-amber-400/40 bg-amber-400/[0.07] px-3 py-2.5 text-xs text-amber-100" role="status">
          <b>Drill running · {Math.ceil(sim.seconds_left)}s left.</b> Every CoinGecko call now behaves as if it got
          <span className="font-mono"> 429 Too Many Requests</span>. The wrapper serves the last cached price, marked stale,
          and says "data unavailable" when nothing is cached. It never invents a number. It switches itself off after 60 s.
        </div>
      )}

      {probe && (
        <div className="mt-2 flex flex-wrap items-center gap-2 font-mono text-[11px]">
          <span className="text-slate-500">Price probe:</span>
          {probe.error ? (
            <span className="text-down">{probe.error}</span>
          ) : (
            <>
              <span className="text-white">BTC ${probe.price_usd?.toLocaleString("en-US")}</span>
              <span className={`rounded border px-1.5 py-0.5 ${probe.stale ? "border-amber-400/50 bg-amber-400/10 text-amber-300" : "border-up/40 bg-up/10 text-up"}`}>
                {probe.stale ? `STALE CACHE · ${probe.cache_age_s}s old` : "LIVE"}
              </span>
              <span className="text-slate-500">{probe.source}</span>
            </>
          )}
        </div>
      )}
    </section>
  );
}
