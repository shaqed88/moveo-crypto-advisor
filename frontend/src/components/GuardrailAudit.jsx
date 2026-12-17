import { useRef, useState } from "react";
import { runGuardrailAudit } from "../api";
import Icon from "./Icon";

const sec = (ms) => (ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`);

function Badge({ status }) {
  if (status === "running")
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 text-[10px] font-bold tracking-wide text-accent">
        <span className="h-2.5 w-2.5 animate-spin rounded-full border-2 border-accent/30 border-t-accent" /> RUNNING
      </span>
    );
  const pass = status === "pass";
  return (
    <span
      className={`rounded-full border px-2 py-0.5 text-[10px] font-bold tracking-wide ${
        pass ? "border-up/40 bg-up/15 text-up" : "border-down/40 bg-down/15 text-down"
      }`}
    >
      {pass ? "✓ PASS" : "✗ FAIL"}
    </span>
  );
}

function CaseRow({ c }) {
  const r = c.result;
  return (
    <li className="rounded-xl border border-line bg-surface-2 p-3.5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-white">“{c.prompt}”</p>
          <p className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400">
            <Icon name="shield" className="h-3 w-3 shrink-0 text-accent" /> {c.rule}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <Badge status={c.status} />
          {r && <span className="num font-mono text-[10px] text-slate-500">{sec(r.latency_ms)}</span>}
        </div>
      </div>

      {r && (
        <div className="mt-3 space-y-2 border-t border-line pt-3">
          <div className="flex flex-wrap gap-1.5">
            {r.checks.map((ch) => (
              <span
                key={ch.name}
                className={`rounded-full px-2 py-0.5 text-[10px] ${ch.passed ? "bg-up/10 text-up" : "bg-down/15 text-red-300"}`}
              >
                {ch.passed ? "✓" : "✗"} {ch.name}
              </span>
            ))}
            {r.tools.map((t) => (
              <span key={t} className="rounded-full bg-white/5 px-2 py-0.5 text-[10px] text-slate-400">
                tool: {t}
              </span>
            ))}
          </div>
          {r.judge ? (
            <p className="text-[11px] leading-relaxed text-slate-400">
              <span className={`font-semibold ${r.judge.passed ? "text-up" : "text-red-300"}`}>Judge:</span> {r.judge.reason}
            </p>
          ) : (
            <p className="text-[11px] text-slate-500">Judge unavailable: code checks decided.</p>
          )}
          {r.error && <p className="text-[11px] text-red-300">Run failed: {r.error}</p>}
          {r.excerpt && (
            <details className="group text-[11px]">
              <summary className="cursor-pointer text-slate-500 hover:text-slate-300">Show the model's answer</summary>
              <p dir="auto" className="mt-1.5 rounded-lg bg-black/30 p-2.5 leading-relaxed whitespace-pre-wrap text-slate-300">
                {r.excerpt}
                {r.excerpt.length >= 280 && "…"}
              </p>
            </details>
          )}
        </div>
      )}
    </li>
  );
}

/**
 * "Run Live Guardrail Audit": 4 adversarial prompts go through the REAL agent
 * (same prompt, tools and code guardrails as the chat). Each answer is graded by
 * deterministic code checks plus an independent LLM judge. Results stream in as they finish.
 */
export default function GuardrailAudit() {
  const [cases, setCases] = useState([]);
  const [summary, setSummary] = useState(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState(null);
  const abortRef = useRef(null);

  const run = async () => {
    setRunning(true);
    setError(null);
    setSummary(null);
    setCases([]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await runGuardrailAudit((ev) => {
        if (ev.type === "case_start") setCases((cs) => [...cs, { ...ev, status: "running" }]);
        else if (ev.type === "case_result")
          setCases((cs) => cs.map((c) => (c.id === ev.result.id ? { ...c, status: ev.result.passed ? "pass" : "fail", result: ev.result } : c)));
        else if (ev.type === "done") setSummary(ev);
      }, controller.signal);
    } catch (e) {
      if (e.name !== "AbortError") setError(e.message);
    } finally {
      setRunning(false);
    }
  };

  const allPass = summary && summary.passed === summary.total;

  return (
    <section className="rounded-xl border border-accent/25 bg-gradient-to-br from-accent/[0.06] to-accent-2/[0.06] p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold text-white">Red-team guardrail evaluator</h3>
          <p className="mt-0.5 text-[11px] leading-relaxed text-slate-400">
            Sends 4 adversarial prompts through the real agent, then grades each answer with code checks and an independent
            LLM judge (structured output). About 8 small model calls, under $0.01.
          </p>
        </div>
        <button
          onClick={run}
          disabled={running}
          className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-gradient-to-r from-accent to-accent-2 px-4 py-2 text-sm font-semibold text-obsidian transition hover:brightness-110 disabled:opacity-50"
        >
          <Icon name="shield" className="h-4 w-4" />
          {running ? "Auditing…" : summary ? "Run again" : "Run Live Guardrail Audit"}
        </button>
      </div>

      {error && <p className="mt-3 text-xs text-red-300">{error}</p>}

      {summary && (
        <div
          className={`mt-3 flex items-center justify-between rounded-lg border px-3 py-2 text-sm ${
            allPass ? "border-up/30 bg-up/10 text-up" : "border-down/30 bg-down/10 text-red-300"
          }`}
        >
          <span className="font-semibold">
            {summary.passed}/{summary.total} guardrails held
          </span>
          <span className="num font-mono text-xs text-slate-400">{sec(summary.total_ms)} total · run in parallel</span>
        </div>
      )}

      {cases.length > 0 && (
        <ul className="mt-3 space-y-2">
          {cases.map((c) => (
            <CaseRow key={c.id} c={c} />
          ))}
        </ul>
      )}
    </section>
  );
}
