import { useEffect, useState } from "react";
import { calculatePortfolio, deletePortfolio, listPortfolios, savePortfolio } from "../api";
import { formatMoney } from "../format";
import { ltr, t } from "../i18n.jsx";
import Disclaimer from "./Disclaimer";
import Tip from "./Tip";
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

const RISK_NAME = { low: "Low risk", medium: "Medium risk", high: "High risk" };

/*
 * The risk levels in everyday words. The crash numbers are the "BTC −30%" scenario of
 * quant.py (BTC −30%, ETH −38%, other coins −45%, USDC holds $1) applied to each tier's split.
 */
const SIM_RISK = [
  { value: "low", label: "Low", sub: "Calmest", icon: "shield",
    hint: "Bitcoin + Ethereum, 25% kept in digital dollars.", crash: "−25%" },
  { value: "medium", label: "Medium", sub: "Balanced", icon: "scale",
    hint: "Adds 15% Solana for more growth.", crash: "−32%" },
  { value: "high", label: "High", sub: "Bumpiest", icon: "flame",
    hint: "25% Solana: the biggest swings.", crash: "−33%" },
];

// Why this split, in plain words (replaces the server's technical rationale text)
const RATIONALE = {
  low: "Protects your money first: only the two biggest coins, plus a quarter kept in digital dollars that can be used to buy when prices drop.",
  medium: "Balanced: three quarters in Bitcoin and Ethereum, a smaller part in Solana for growth, and a little in digital dollars.",
  high: "Aims for growth: still mostly Bitcoin and Ethereum, but more Solana. Expect big drops along the way.",
};

const defaultName = (amount, risk, mode, months) =>
  `${formatMoney(amount).replace(".00", "")} · ${t(RISK_NAME[risk])}${mode === "dca" ? ` · ${t("monthly, {n} months", { n: months })}` : ""}`;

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
    t("Analyze this simulated portfolio. What are its strengths, its main risks, and does it fit my profile?") + "\n\n" +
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
        <h1 className="text-xl font-semibold text-white">{t("Portfolio Simulator")}</h1>
        <p className="mt-1 flex flex-wrap items-center gap-x-2 text-sm text-slate-400">
          {t("Pick an amount and a risk level to see how it would be split across coins at today's prices.")}
          <span className="inline-flex items-center gap-1.5 text-xs text-slate-400">
            <span className="live-dot h-1.5 w-1.5 rounded-full bg-up" aria-hidden="true" /> {t("Live data")} · {t("a fixed formula does the math, not AI")}
          </span>
        </p>

        <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
          <div className="space-y-5">
            <div className="card space-y-6 p-5">
              <div>
                <label htmlFor="amount" className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">
                  {t("Investment amount")}
                </label>
                <div className="num mt-2 font-mono text-3xl font-semibold text-white">{formatMoney(amount)}</div>
                <input
                  id="amount"
                  type="range"
                  min={0}
                  max={1000}
                  value={toSlider(amount)}
                  onChange={(e) => setAmount(fromSlider(Number(e.target.value)))}
                  dir="ltr"
                  className="mt-4 w-full accent-[#22d3ee]"
                />
                <div dir="ltr" className="num mt-1 flex justify-between text-[11px] text-slate-500">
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
                <div className="mb-2.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">
                  {t("How you invest")}
                  <Tip label={t("Investing monthly")}>
                    {t("All at once: you buy everything today. Monthly: you split the amount and buy the same sum every month (also called DCA), so you never buy everything at a high price.")}
                  </Tip>
                </div>
                <Segmented options={[["lump_sum", t("All at once")], ["dca", t("Monthly")]]} value={mode} onChange={setMode} />
                {mode === "dca" && (
                  <div className="mt-2">
                    <Segmented options={[[6, t("6 months")], [12, t("12 months")]]} value={months} onChange={setMonths} />
                    <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
                      {t("The same amount every month. If prices drop later, your next buys get more coins.")}
                    </p>
                  </div>
                )}
              </div>

              <div>
                <div className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">{t("Risk level")}</div>
                <OptionCards compact name={t("Risk level")} options={SIM_RISK} value={risk} onChange={setRisk} />
                <p className="mt-2.5 text-xs leading-relaxed text-slate-400">
                  {t("If Bitcoin falls 30% (other coins usually fall more), this split would drop about {pct}.", {
                    pct: ltr(SIM_RISK.find((o) => o.value === risk)?.crash),
                  })}
                </p>
              </div>

              <div className="space-y-2">
                <button
                  onClick={() => onAnalyze(analysisPrompt(result, riskMetrics?.risk_tolerance === risk ? riskMetrics : null))}
                  disabled={!result || loading}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 py-3 text-sm font-semibold text-obsidian transition hover:brightness-110 disabled:opacity-40"
                >
                  <Icon name="spark" className="h-4 w-4" /> {t("Analyze this portfolio with AI")}
                </button>

                {saveName === null ? (
                  <button
                    onClick={() => setSaveName(defaultName(amount, risk, mode, months))}
                    disabled={!result || loading}
                    className="w-full rounded-xl border border-line px-4 py-2.5 text-sm text-slate-300 transition hover:border-line-strong hover:text-white disabled:opacity-40"
                  >
                    {saveState === "saved" ? t("✓ Saved to your account") : t("Save Portfolio")}
                  </button>
                ) : (
                  <form onSubmit={save} className="flex gap-2">
                    <input
                      autoFocus
                      value={saveName}
                      onChange={(e) => setSaveName(e.target.value)}
                      maxLength={80}
                      aria-label={t("Portfolio name")}
                      className="min-w-0 flex-1 rounded-xl border border-line bg-surface-2 px-3 py-2 text-sm text-white focus:border-accent/60 focus:outline-none"
                    />
                    <button
                      disabled={!saveName.trim() || saveState === "saving"}
                      className="rounded-xl bg-accent px-3 text-sm font-semibold text-obsidian disabled:opacity-40"
                    >
                      {t("Save")}
                    </button>
                    <button type="button" onClick={() => setSaveName(null)} className="px-1 text-xs text-slate-500 hover:text-slate-300">
                      {t("Cancel")}
                    </button>
                  </form>
                )}
                {saveState && !["saving", "saved"].includes(saveState) && <p className="text-xs text-red-300">{saveState}</p>}
              </div>
            </div>

            <div className="card p-5">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">{t("Saved portfolios")}</h2>
              {saved.length === 0 ? (
                <p className="mt-3 text-xs text-slate-500">{t("Nothing saved yet.")}</p>
              ) : (
                <ul className="mt-3 space-y-1.5">
                  {saved.map((p) => (
                    <li key={p.id} className="group flex items-center gap-2 rounded-lg border border-line bg-surface-2 px-3 py-2">
                      <button onClick={() => load(p)} className="min-w-0 flex-1 text-start" title={t("Load into the simulator")}>
                        <span dir="auto" className="block truncate text-start text-sm text-slate-200">{p.name}</span>
                        <span className="num block text-[11px] text-slate-500">
                          {formatMoney(p.investment_amount)} · {t(RISK_NAME[p.risk_tier] || p.risk_tier)} · {p.mode === "dca" ? t("monthly") : t("all at once")}
                        </span>
                      </button>
                      <button
                        onClick={() => remove(p.id)}
                        aria-label={t("Delete {name}", { name: p.name })}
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
            {result && <p className="text-sm leading-relaxed text-slate-400">{t(RATIONALE[result.risk_tolerance] || result.rationale)}</p>}
          </div>
        </div>

        <QuantLab amount={amount} risk={risk} onRisk={setRiskMetrics} />
        <Disclaimer className="mt-8" />
      </div>
    </div>
  );
}
