import { useEffect, useState } from "react";
import { calculatePortfolio, deletePortfolio, listPortfolios, savePortfolio } from "../api";
import { formatMoney } from "../format";
import { RISK } from "../profile";
import AllocationCard from "./AllocationCard";
import Icon from "./Icon";
import OptionCards from "./OptionCards";
import QuantLab from "./quant/QuantLab";

const MIN = 500;
const MAX = 100_000;
const PRESETS = [1_000, 5_000, 10_000, 50_000];

// Slider moves on a log scale: $500 to $2k gets as much travel as $25k to $100k.
const toSlider = (amount) => Math.round((Math.log(amount / MIN) / Math.log(MAX / MIN)) * 1000);
const fromSlider = (pos) => {
  const raw = MIN * Math.pow(MAX / MIN, pos / 1000);
  const step = raw < 2_000 ? 50 : raw < 20_000 ? 250 : 1_000;
  return Math.min(MAX, Math.max(MIN, Math.round(raw / step) * step));
};

const defaultName = (amount, risk, mode, months) =>
  `${formatMoney(amount).replace(".00", "")} ${risk[0].toUpperCase() + risk.slice(1)}-Risk${mode === "dca" ? ` · DCA ${months}m` : ""}`;

/** The exact numbers handed to the AI: it explains them, it does not recompute them. */
function analysisPrompt(alloc, risk) {
  const breakdown = {
    investment_amount_usd: alloc.investment_amount_usd,
    risk_tier: alloc.risk_tolerance,
    mode: alloc.mode,
    lines: alloc.lines.map(({ symbol, percent, usd, price_usd, quantity }) => ({ symbol, percent, usd, price_usd, quantity })),
    ...(alloc.dca ? { dca: { months: alloc.dca.months, monthly_usd: alloc.dca.monthly_usd } } : {}),
    prices_fetched_at: alloc.fetched_at,
    ...(risk
      ? {
          risk_metrics: {
            window: `${risk.start_date} to ${risk.end_date}`,
            annualized_volatility_pct: risk.annualized_volatility_pct,
            sharpe_ratio: risk.sharpe_ratio,
            var_95_daily_usd: risk.var_95_daily_usd,
            max_drawdown_pct: risk.max_drawdown_pct,
            diversification_score: risk.diversification.score,
          },
        }
      : {}),
  };
  return (
    "Analyze this simulated portfolio. What are its strengths, its main risks, and does it fit my profile?\n\n" +
    "```json\n" + JSON.stringify(breakdown, null, 2) + "\n```"
  );
}

function Segmented({ options, value, onChange }) {
  return (
    <div className="grid gap-1 rounded-xl border border-line bg-surface-2 p-1" style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}>
      {options.map(([v, label]) => (
        <button
          key={v}
          type="button"
          onClick={() => onChange(v)}
          aria-pressed={value === v}
          className={`rounded-lg px-2 py-1.5 text-xs font-medium transition ${
            value === v ? "bg-white/[0.08] text-white" : "text-slate-500 hover:text-slate-300"
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

export default function PortfolioView({ defaultRisk, onAnalyze }) {
  const [amount, setAmount] = useState(5_000);
  const [risk, setRisk] = useState(defaultRisk || "medium");
  const [mode, setMode] = useState("lump_sum"); // "lump_sum" | "dca"
  const [months, setMonths] = useState(12);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [riskMetrics, setRiskMetrics] = useState(null);

  const [saved, setSaved] = useState([]);
  const [saveName, setSaveName] = useState(null); // null = save form closed
  const [saveState, setSaveState] = useState(null); // null | "saving" | "saved" | error message

  useEffect(() => {
    listPortfolios().then(setSaved).catch(() => {});
  }, []);

  // Recalculate (debounced) whenever the inputs change. Prices are cached server-side for 60 s.
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setSaveState(null);
    const id = setTimeout(() => {
      calculatePortfolio(amount, risk, mode, months)
        .then((r) => alive && (setResult(r), setError(null)))
        .catch((e) => alive && setError(e.message))
        .finally(() => alive && setLoading(false));
    }, 250);
    return () => {
      alive = false;
      clearTimeout(id);
    };
  }, [amount, risk, mode, months]);

  const save = async (e) => {
    e.preventDefault();
    setSaveState("saving");
    try {
      const row = await savePortfolio(saveName.trim(), result);
      setSaved((s) => [row, ...s]);
      setSaveName(null);
      setSaveState("saved");
    } catch (err) {
      setSaveState(err.message);
    }
  };

  const load = (p) => {
    const a = p.allocation_data;
    setAmount(Math.min(MAX, Math.max(MIN, a.investment_amount_usd)));
    setRisk(a.risk_tolerance);
    setMode(a.mode);
    if (a.dca) setMonths(a.dca.months);
  };

  const remove = async (id) => {
    await deletePortfolio(id).catch(() => {});
    setSaved((s) => s.filter((p) => p.id !== id));
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-4 pt-8 pb-16 sm:px-6">
        <h1 className="text-xl font-semibold text-white">Portfolio Simulator</h1>
        <p className="mt-1 text-xs text-slate-500">
          See how an amount splits across a risk tier at live prices. The math is done by a deterministic calculator, not by AI.
        </p>

        <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
          <div className="space-y-5">
            <div className="card space-y-6 p-5">
              <div>
                <label htmlFor="amount" className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">
                  Investment amount
                </label>
                <div className="num mt-2 font-mono text-3xl font-semibold text-white">{formatMoney(amount)}</div>
                <input
                  id="amount"
                  type="range"
                  min={0}
                  max={1000}
                  value={toSlider(amount)}
                  onChange={(e) => setAmount(fromSlider(Number(e.target.value)))}
                  className="mt-4 w-full accent-[#22d3ee]"
                />
                <div className="num mt-1 flex justify-between text-[11px] text-slate-500">
                  <span>$500</span>
                  <span>$100,000</span>
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {PRESETS.map((p) => (
                    <button
                      key={p}
                      onClick={() => setAmount(p)}
                      className={`num rounded-full border px-2.5 py-1 text-[11px] transition ${
                        amount === p ? "border-accent/60 bg-accent/10 text-accent" : "border-line text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      ${p.toLocaleString("en-US")}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">How you invest</div>
                <Segmented options={[["lump_sum", "One-Time Investment"], ["dca", "Monthly DCA"]]} value={mode} onChange={setMode} />
                {mode === "dca" && (
                  <div className="mt-2">
                    <Segmented options={[[6, "6 months"], [12, "12 months"]]} value={months} onChange={setMonths} />
                    <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
                      Dollar-cost averaging: the same amount every month, which reduces the risk of buying everything at a peak.
                    </p>
                  </div>
                )}
              </div>

              <div>
                <div className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">Risk tier</div>
                <OptionCards compact name="Risk tier" options={RISK} value={risk} onChange={setRisk} />
              </div>

              <div className="space-y-2">
                <button
                  onClick={() => onAnalyze(analysisPrompt(result, riskMetrics?.risk_tolerance === risk ? riskMetrics : null))}
                  disabled={!result || loading}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 py-3 text-sm font-semibold text-obsidian transition hover:brightness-110 disabled:opacity-40"
                >
                  <Icon name="spark" className="h-4 w-4" /> Analyze this portfolio with AI
                </button>

                {saveName === null ? (
                  <button
                    onClick={() => setSaveName(defaultName(amount, risk, mode, months))}
                    disabled={!result || loading}
                    className="w-full rounded-xl border border-line px-4 py-2.5 text-sm text-slate-300 transition hover:border-line-strong hover:text-white disabled:opacity-40"
                  >
                    {saveState === "saved" ? "✓ Saved to your account" : "Save Portfolio"}
                  </button>
                ) : (
                  <form onSubmit={save} className="flex gap-2">
                    <input
                      autoFocus
                      value={saveName}
                      onChange={(e) => setSaveName(e.target.value)}
                      maxLength={80}
                      aria-label="Portfolio name"
                      className="min-w-0 flex-1 rounded-xl border border-line bg-surface-2 px-3 py-2 text-sm text-white focus:border-accent/60 focus:outline-none"
                    />
                    <button
                      disabled={!saveName.trim() || saveState === "saving"}
                      className="rounded-xl bg-accent px-3 text-sm font-semibold text-obsidian disabled:opacity-40"
                    >
                      Save
                    </button>
                    <button type="button" onClick={() => setSaveName(null)} className="px-1 text-xs text-slate-500 hover:text-slate-300">
                      Cancel
                    </button>
                  </form>
                )}
                {saveState && !["saving", "saved"].includes(saveState) && <p className="text-xs text-red-300">{saveState}</p>}
              </div>
            </div>

            <div className="card p-5">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">Saved portfolios</h2>
              {saved.length === 0 ? (
                <p className="mt-3 text-xs text-slate-500">Nothing saved yet.</p>
              ) : (
                <ul className="mt-3 space-y-1.5">
                  {saved.map((p) => (
                    <li key={p.id} className="group flex items-center gap-2 rounded-lg border border-line bg-surface-2 px-3 py-2">
                      <button onClick={() => load(p)} className="min-w-0 flex-1 text-left" title="Load into the simulator">
                        <span className="block truncate text-sm text-slate-200">{p.name}</span>
                        <span className="num block text-[11px] text-slate-500">
                          {formatMoney(p.investment_amount)} · {p.risk_tier} · {p.mode === "dca" ? "DCA" : "one-time"}
                        </span>
                      </button>
                      <button
                        onClick={() => remove(p.id)}
                        aria-label={`Delete ${p.name}`}
                        className="rounded-md p-1.5 text-slate-600 hover:bg-down/15 hover:text-red-300"
                      >
                        <Icon name="trash" className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className={`transition-opacity ${loading ? "opacity-60" : ""}`}>
            {error && <div className="card border-down/30 p-4 text-sm text-red-300">{error}</div>}
            {result && <AllocationCard allocation={result} />}
            {!result && !error && <div className="card h-[360px] animate-pulse bg-white/[0.02]" />}
            {result && <p className="text-xs leading-relaxed text-slate-500">{result.rationale}</p>}
            <p className="mt-3 text-[11px] text-slate-600">
              Not Financial Advice (NFA). Model allocations are for educational purposes only. Crypto is highly volatile.
            </p>
          </div>
        </div>

        <QuantLab amount={amount} risk={risk} onRisk={setRiskMetrics} />
      </div>
    </div>
  );
}
