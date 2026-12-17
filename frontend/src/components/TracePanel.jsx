import { useState } from "react";

const MODEL_STYLE = {
  "openrouter:free": "border-up/40 bg-up/10 text-up",
  "claude-haiku": "border-accent/40 bg-accent/10 text-accent",
  "rule-fallback": "border-amber-400/40 bg-amber-400/10 text-amber-300",
};
const ms = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${n}ms`);

/** "How I got this": a collapsible DevTools-style trace of one AI answer. */
export default function TracePanel({ trace, className = "" }) {
  const [open, setOpen] = useState(false);
  if (!trace) return null;
  const tools = trace.tools_called || [];
  const max = Math.max(trace.total_latency_ms, ...tools.map((t) => t.latency_ms), 1);

  return (
    <div className={`mt-3 ${className}`}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-slate-500 transition hover:text-slate-300"
      >
        <span className={`inline-block transition-transform ${open ? "rotate-90" : ""}`}>▸</span>
        How I got this
        <span className="normal-case tracking-normal text-slate-600">
          · {trace.model_used} · {ms(trace.total_latency_ms)} · ${trace.estimated_cost_usd.toFixed(trace.estimated_cost_usd ? 5 : 2)}
        </span>
      </button>

      {open && (
        <div className="mt-2 rounded-lg border border-line bg-[#05070c] p-3 font-mono text-[11px] text-slate-300">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className={`rounded border px-1.5 py-0.5 ${MODEL_STYLE[trace.model_used] || MODEL_STYLE["rule-fallback"]}`}>
              {trace.model_used}
            </span>
            {trace.cache_hit && <span className="rounded border border-sky-400/40 bg-sky-400/10 px-1.5 py-0.5 text-sky-300">cache hit</span>}
            <span className="rounded border border-line px-1.5 py-0.5 text-slate-400">total {ms(trace.total_latency_ms)}</span>
            <span className="rounded border border-line px-1.5 py-0.5 text-slate-400">
              cost ${trace.estimated_cost_usd.toFixed(trace.estimated_cost_usd ? 5 : 2)}
            </span>
          </div>
          <div className="mt-1.5 truncate text-[10px] text-slate-500" title={trace.model_label}>{trace.model_label}</div>

          {tools.length > 0 ? (
            <div className="mt-2.5 space-y-1.5">
              {tools.map((t, i) => (
                <div key={i} className="grid grid-cols-[minmax(0,9.5rem)_1fr_3.5rem] items-center gap-2" title={t.summary}>
                  <span className={`truncate ${t.status === "ok" ? "text-slate-300" : "text-down"}`}>
                    {t.status === "ok" ? "✓" : "✕"} {t.name}
                  </span>
                  <div className="h-1.5 rounded bg-white/5">
                    <div
                      className={`h-full rounded ${t.status === "ok" ? "bg-accent/70" : "bg-down/70"}`}
                      style={{ width: `${Math.max((t.latency_ms / max) * 100, 2)}%` }}
                    />
                  </div>
                  <span className="text-right text-slate-500">{ms(t.latency_ms)}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-2 text-slate-500">No tools called: answered from the conversation.</p>
          )}
        </div>
      )}
    </div>
  );
}
