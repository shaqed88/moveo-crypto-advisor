import { t } from "../i18n.jsx";
import { useEffect, useRef, useState } from "react";
import { runCommittee } from "../api";
import { changeClass, formatPct, formatUsd } from "../format";
import Icon from "./Icon";

const QUICK = ["BTC", "ETH", "SOL", "BNB", "XRP"];
// Shown while the agents work (the real pipeline: data -> bull + bear in parallel, quant -> chief)
const STAGES = [
  "Pulling live price, news and Fear & Greed…",
  "Bull and Bear agents are reading the evidence…",
  "Quant agent is computing volatility, drawdown and VaR…",
  "Chief Synthesizer is weighing the debate for your profile…",
];
const STANCE_STYLE = {
  "Lean Bullish": "border-up/40 bg-up/10 text-up",
  "Lean Bearish": "border-down/40 bg-down/10 text-red-300",
  Balanced: "border-accent/40 bg-accent/10 text-accent",
};

function Confidence({ value, tone }) {
  return (
    <span className="flex gap-0.5" aria-label={t("Confidence {n} of 5", { n: value })}>
      {[1, 2, 3, 4, 5].map((i) => (
        <span key={i} className={`h-1.5 w-3 rounded-full ${i <= value ? tone : "bg-white/10"}`} />
      ))}
    </span>
  );
}

function Column({ title, icon, tone, bar, data, footer }) {
  return (
    <section className={`flex flex-col rounded-xl border bg-white/[0.02] p-4 ${tone}`}>
      <header className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
          <span aria-hidden="true">{icon}</span> {title}
        </h3>
        {data.confidence != null && <Confidence value={data.confidence} tone={bar} />}
      </header>
      {data.headline && <p className="mt-2 text-[13px] font-medium leading-snug text-slate-100">{data.headline}</p>}
      <ul className="mt-3 flex-1 space-y-2">
        {(data.points || []).map((p, i) => (
          <li key={i} className="flex gap-2 text-xs leading-relaxed text-slate-300">
            <span className={`mt-1.5 h-1 w-1 shrink-0 rounded-full ${bar}`} />
            <span>{p}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[10px] text-slate-500">{footer}</p>
    </section>
  );
}

/** Deep Committee Analysis: Bull case | Bear case | Quant risk, then the Chief's verdict. */
export default function CommitteeModal({ coin: initialCoin, onClose, onAsk }) {
  const [coin, setCoin] = useState(initialCoin || "BTC");
  const [input, setInput] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [stage, setStage] = useState(0);
  const run = useRef(0);

  useEffect(() => {
    const id = ++run.current;
    setResult(null);
    setError(null);
    setStage(0);
    const timer = setInterval(() => setStage((s) => Math.min(s + 1, STAGES.length - 1)), 3500);
    runCommittee(coin)
      .then((r) => id === run.current && setResult(r))
      .catch((e) => id === run.current && setError(e.message))
      .finally(() => clearInterval(timer));
    return () => clearInterval(timer);
  }, [coin]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const v = result?.verdict;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 backdrop-blur-sm sm:items-center sm:p-4"
      onClick={onClose} role="dialog" aria-modal="true" aria-labelledby="committee-title">
      <div className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-t-2xl border border-line-strong bg-[#0B1120] shadow-2xl sm:rounded-2xl"
        onClick={(e) => e.stopPropagation()}>
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          <div>
            <h2 id="committee-title" className="flex items-center gap-2 text-base font-semibold text-white">
              <Icon name="scale" className="h-5 w-5 text-accent" /> {t("Investment committee")}
            </h2>
            <p className="text-xs text-slate-500">{t("An optimist (bull), a skeptic (bear) and a risk calculator look at one coin, then a verdict for your profile")}</p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {QUICK.map((c) => (
              <button key={c} onClick={() => setCoin(c)}
                className={`rounded-full border px-2.5 py-1 text-xs font-medium transition ${
                  coin.toUpperCase() === c ? "border-accent/50 bg-accent/15 text-accent" : "border-line text-slate-400 hover:text-white"}`}>
                {c}
              </button>
            ))}
            <form onSubmit={(e) => { e.preventDefault(); if (input.trim()) { setCoin(input.trim()); setInput(""); } }}>
              <input value={input} onChange={(e) => setInput(e.target.value)} placeholder={t("Any coin…")} maxLength={40}
                aria-label={t("Analyze another coin")}
                className="w-24 rounded-full border border-line bg-black/30 px-3 py-1 text-xs text-white placeholder:text-slate-600 focus:border-accent/60 focus:outline-none" />
            </form>
            <button onClick={onClose} aria-label={t("Close")} className="ms-1 rounded-lg p-1.5 text-slate-400 hover:bg-white/5 hover:text-white">
              <Icon name="close" className="h-4 w-4" />
            </button>
          </div>
        </header>

        <div className="overflow-y-auto p-5">
          {error && (
            <p role="alert" className="rounded-lg border border-down/30 bg-down/10 px-3 py-2 text-sm text-red-300">{error}</p>
          )}
          {!result && !error && (
            <div className="py-10 text-center" aria-busy="true">
              <div className="mx-auto mb-5 grid max-w-md grid-cols-3 gap-3">
                {["border-up/40", "border-down/40", "border-accent/40"].map((b, i) => (
                  <div key={i} className={`h-24 animate-pulse rounded-xl border bg-white/[0.02] ${b}`} style={{ animationDelay: `${i * 150}ms` }} />
                ))}
              </div>
              <p className="text-sm text-slate-300" aria-live="polite">{t(STAGES[stage])}</p>
              <p className="mt-1 text-xs text-slate-500">{t("Analyzing {coin} · usually 10-20 seconds", { coin: coin.toUpperCase() })}</p>
            </div>
          )}
          {result && (
            <>
              <div className="num mb-4 flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <span className="text-lg font-semibold text-white">{result.coin.name} <span className="text-slate-500">{result.coin.symbol}</span></span>
                <span className="font-mono text-white">{formatUsd(result.coin.price_usd)}</span>
                <span className={`font-mono text-sm ${changeClass(result.coin.change_24h_pct)}`}>{formatPct(result.coin.change_24h_pct)} {t("24h")}</span>
                {result.fear_greed && (
                  <span className="text-xs text-slate-400">{t("Fear & Greed Index")} {result.fear_greed.value} · {t(result.fear_greed.classification)}</span>
                )}
              </div>

              <div className="grid gap-3 md:grid-cols-3">
                <Column title={t("Bull case (optimist)")} icon="🐂" tone="border-up/30" bar="bg-up" data={result.bull} footer={result.bull.model} />
                <Column title={t("Bear case (skeptic)")} icon="🐻" tone="border-down/30" bar="bg-down" data={result.bear} footer={result.bear.model} />
                <Column title={t("Risk numbers")} icon="📐" tone="border-accent/30" bar="bg-accent"
                  data={result.quant ? { headline: t("{level} risk · {n}-day window", { level: t(result.quant.risk_level), n: result.quant.window_days }), points: result.quant.points }
                    : { points: [t("Price history unavailable right now.")] }}
                  footer={t("Fixed formula (quant.py) · no AI math")} />
              </div>

              {v && (
                <section className={`mt-4 rounded-xl border p-4 ${STANCE_STYLE[v.stance] || STANCE_STYLE.Balanced}`}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">{t("Verdict")}</span>
                    <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${STANCE_STYLE[v.stance]}`}>{t(v.stance)}</span>
                  </div>
                  <p dir="auto" className="mt-2 text-sm leading-relaxed text-slate-100">{v.summary}</p>
                  <p className="mt-2 text-sm leading-relaxed text-slate-300"><span className="font-medium text-white">{t("For you:")} </span>{v.fit_for_you}</p>
                  {v.watch?.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      <span className="text-[11px] text-slate-500">{t("Watch:")}</span>
                      {v.watch.map((w) => <span key={w} className="rounded-full bg-white/5 px-2 py-0.5 text-[11px] text-slate-300">{w}</span>)}
                    </div>
                  )}
                  <p className="mt-3 border-t border-white/10 pt-2 text-[11px] text-slate-400">⚠ {v.disclaimer}</p>
                </section>
              )}

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500">
                <span>{v?.model} · {result.cached ? t("cached (15 min)") : `${(result.latency_ms / 1000).toFixed(1)} s`} · {result.sources.join(" · ")}</span>
                {onAsk && (
                  <button onClick={() => { onAsk(t("The committee on {symbol} came out \"{stance}\". Walk me through the bull and bear cases and what it means for my plan.", { symbol: result.coin.symbol, stance: v?.stance })); onClose(); }}
                    className="inline-flex items-center gap-1 rounded-lg border border-accent/40 bg-accent/10 px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent/20">
                    {t("Discuss with the AI Advisor")} <Icon name="arrow" className="h-3.5 w-3.5 rtl:rotate-180" />
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
