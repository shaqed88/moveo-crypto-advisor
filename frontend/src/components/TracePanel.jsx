import { t } from "../i18n.jsx";
import { useState } from "react";

const MODEL_STYLE = {
  "openrouter:free": "border-up/40 text-up",
  "claude-haiku": "border-accent/40 text-accent",
  "rule-fallback": "border-amber-400/40 text-amber-300",
};
const ms = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${n}ms`);

function Cell({ label, children, className = "text-slate-200" }) {
  return (
    <div className="bg-surface-2 px-3 py-2">
      <dt className="text-[10px] text-slate-500">{label}</dt>
      <dd className={`mt-0.5 truncate ${className}`}>{children}</dd>
    </div>
  );
}

/** "How I got this": a collapsible DevTools-style trace of one AI answer. */
export default function TracePanel({ trace, className = "" }) {
  const [open, setOpen] = useState(false);
  if (!trace) return null;
  const tools = trace.tools_called || [];
  const max = Math.max(...tools.map((t) => t.latency_ms), 1);
  const cost = `$${trace.estimated_cost_usd.toFixed(trace.estimated_cost_usd ? 5 : 2)}`;

  return (
    <div dir="ltr" className={`mt-4 min-w-0 font-mono ${open ? "w-full" : ""} ${className}`}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex max-w-full items-center gap-2 text-[11px] text-slate-500 transition-colors hover:text-slate-200"
      >
        <span aria-hidden="true" className={`transition-transform ${open ? "rotate-90" : ""}`}>▸</span>
        <span className="whitespace-nowrap">{t("How I got this")}</span>
        <span className="truncate text-slate-600">{ms(trace.total_latency_ms)} · {cost}</span>
      </button>

      {open && (
        <div className="mt-2 overflow-hidden rounded-lg border border-line-strong bg-obsidian text-[11px] text-slate-300">
          <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
            <span className={`rounded border px-1.5 py-0.5 ${MODEL_STYLE[trace.model_used] || MODEL_STYLE["rule-fallback"]}`}>{trace.model_used}</span>
            <span className="min-w-0 flex-1 truncate text-slate-500" title={trace.model_label}>{trace.model_label}</span>
          </div>
          <dl className="grid grid-cols-3 gap-px border-b border-line bg-line">
            <Cell label="Total time">{ms(trace.total_latency_ms)}</Cell>
            <Cell label="Cache" className={trace.cache_hit ? "text-up" : "text-slate-200"}>{trace.cache_hit ? "hit" : "miss"}</Cell>
            <Cell label="Est. cost">{cost}</Cell>
          </dl>
          {tools.length > 0 ? (
            <ul className="divide-y divide-line">
              {tools.map((t, i) => {
                const ok = t.status === "ok";
                return (
                  <li key={i} className="px-3 py-2">
                    <div className="grid grid-cols-[minmax(0,1fr)_minmax(3rem,30%)_3.25rem] items-center gap-3">
                      <span className="flex min-w-0 items-center gap-2">
                        <span aria-label={ok ? "ok" : "failed"} role="img" className={`h-1.5 w-1.5 shrink-0 rounded-full ${ok ? "bg-up" : "bg-down"}`} />
                        <span className={`truncate ${ok ? "text-slate-200" : "text-red-300"}`}>{t.name}</span>
                      </span>
                      <span className="h-1 bg-white/5">
                        <span className={`block h-full ${ok ? "bg-accent/70" : "bg-down/70"}`} style={{ width: `${Math.max((t.latency_ms / max) * 100, 2)}%` }} />
                      </span>
                      <span className="text-end text-slate-400">{ms(t.latency_ms)}</span>
                    </div>
                    {t.summary && <p className="mt-1 truncate ps-3.5 text-[10px] text-slate-500" title={t.summary} dir="auto">{t.summary}</p>}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="px-3 py-2.5 text-slate-500">No tools called.</p>
          )}
        </div>
      )}
    </div>
  );
}
