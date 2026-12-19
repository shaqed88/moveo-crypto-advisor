import { t } from "../../i18n.jsx";
import { useState } from "react";
import { formatMoney } from "../../format";

/** Plain-English explanation + the exact formula, shown on hover or keyboard focus. */
export function InfoTip({ title, children }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-flex" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        aria-label={t("What is {title}?", { title })}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={() => setOpen((o) => !o)}
        className="relative grid h-4 w-4 place-items-center rounded-full border border-line-strong before:absolute before:-inset-1.5 text-[9px] font-bold text-slate-400 hover:text-white"
      >
        ?
      </button>
      {open && (
        <span
          role="tooltip"
          className="absolute top-6 left-1/2 z-30 w-64 -translate-x-1/2 rounded-lg border border-line-strong bg-obsidian p-3 text-start text-[11px] leading-relaxed font-normal tracking-normal text-slate-300 normal-case shadow-2xl"
        >
          {children}
        </span>
      )}
    </span>
  );
}

const tone = { good: "text-up", ok: "text-amber-300", bad: "text-down", neutral: "text-white" };

function Metric({ label, value, sub, level = "neutral", tip, compact }) {
  return (
    <div className={`rounded-xl border border-line bg-surface-2 ${compact ? "p-3" : "p-4"}`}>
      <div className="flex items-center gap-1.5 text-[10px] font-semibold tracking-[0.1em] text-slate-500 uppercase">
        {label}
        <InfoTip title={label}>{tip}</InfoTip>
      </div>
      <div className={`num mt-1.5 font-mono font-semibold ${compact ? "text-lg" : "text-2xl"} ${tone[level]}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-slate-500">{sub}</div>}
    </div>
  );
}

const sharpeLevel = (s) => (s == null ? "neutral" : s >= 1 ? "good" : s >= 0 ? "ok" : "bad");
const volLevel = (v) => (v < 30 ? "good" : v < 60 ? "ok" : "bad");

/** The 4 headline numbers from the quant engine (POST /api/quant/risk or the agent's tool). */
export function MetricCards({ risk, compact = false }) {
  const { annualized_volatility_pct: vol, sharpe_ratio: sharpe, var_95_daily_usd: varUsd, var_95_daily_pct: varPct } = risk;
  return (
    <div className={`grid grid-cols-2 gap-2.5 ${compact ? "" : "lg:grid-cols-4"}`}>
      <Metric
        compact={compact}
        label={t("Yearly swings (volatility)")}
        value={`${vol.toFixed(1)}%`}
        sub={t("How wildly the value swings")}
        level={volLevel(vol)}
        tip={
          <>
            <b className="text-white">{t("How much the portfolio bounces around in a year.")}</b> {t("Stocks are usually 15–20%; crypto is often 50%+.")}
            <br />
            <span className="font-mono text-slate-400">σ(daily log returns) × √365</span>
          </>
        }
      />
      <Metric
        compact={compact}
        label={t("Sharpe ratio")}
        value={sharpe == null ? "—" : sharpe.toFixed(2)}
        sub={t("vs. {pct}% risk-free", { pct: risk.risk_free_rate_pct })}
        level={sharpeLevel(sharpe)}
        tip={
          <>
            <b className="text-white">{t("Return earned per unit of risk.")}</b> {t("Above 1 is good; below 0 means a safe government bond did better over this period.")}
            <br />
            <span className="font-mono text-slate-400">(annual return − 4.5%) ÷ annual volatility</span>
          </>
        }
      />
      <Metric
        compact={compact}
        label={t("Bad-day loss (95% VaR)")}
        value={formatMoney(varUsd)}
        sub={t("{pct}% on a bad day", { pct: varPct.toFixed(2) })}
        level="bad"
        tip={
          <>
            <b className="text-white">{t("Value at Risk.")}</b> {t("On 19 days out of 20 the daily loss was smaller than this. On the worst 1 in 20 days it was bigger. It is not the worst case.")}
            <br />
            <span className="font-mono text-slate-400">5th percentile of daily returns × amount</span>
          </>
        }
      />
      <Metric
        compact={compact}
        label={t("Max drawdown")}
        value={`${risk.max_drawdown_pct.toFixed(1)}%`}
        sub={`${risk.max_drawdown_peak_date} → ${risk.max_drawdown_trough_date}`}
        level="bad"
        tip={
          <>
            <b className="text-white">{t("The biggest fall from a high point to a later low.")}</b> {t("It shows the pain you would have had to sit through.")}
            <br />
            <span className="font-mono text-slate-400">min(value ÷ running peak − 1)</span>
          </>
        }
      />
    </div>
  );
}

/** Diversification score bar plus the correlation pairs behind it. */
export function Diversification({ risk }) {
  const d = risk.diversification;
  const color = d.score >= 70 ? "#10b981" : d.score >= 40 ? "#fbbf24" : "#ef4444";
  return (
    <div className="rounded-xl border border-line bg-surface-2 p-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-[10px] font-semibold tracking-[0.1em] text-slate-500 uppercase">
          {t("Diversification score")}
          <InfoTip title={t("Diversification score")}>
            <b className="text-white">{t("0–100: how well the portfolio spreads risk.")}</b> {t("Half comes from how evenly the money is spread (effective assets = 1 ÷ Σw²), half from how differently the coins move (1 − average correlation). Crypto coins usually move together, so the score stays moderate.")}
          </InfoTip>
        </div>
        <span className="num font-mono text-sm font-semibold" style={{ color }}>
          {d.score}/100 · {t(d.label)}
        </span>
      </div>
      <div className="mt-2.5 h-2 overflow-hidden rounded-full bg-white/5">
        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${d.score}%`, background: color }} />
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5 text-[11px]">
        <span className="rounded-full bg-white/5 px-2 py-0.5 text-slate-400">
          {t("Effective assets")} <b className="num text-slate-200">{d.effective_assets}</b>
        </span>
        {risk.correlations.map((c) => (
          <span key={c.a + c.b} className="rounded-full bg-white/5 px-2 py-0.5 text-slate-400">
            ρ {c.a}/{c.b} <b className="num text-slate-200">{c.rho.toFixed(2)}</b>
          </span>
        ))}
      </div>
    </div>
  );
}

/** Compact risk card for inside a chat answer (generative UI). */
export function RiskWidget({ risk }) {
  return (
    <div className="card mb-4 p-4">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <div className="text-[11px] tracking-wide text-slate-500 uppercase">{t("Risk numbers")} · {t("{n} days", { n: risk.window_days })}</div>
          <div className="num text-sm font-semibold text-white">
            {formatMoney(risk.investment_amount_usd)} <span className="text-slate-400">{t("{risk}-risk portfolio", { risk: t(risk.risk_tolerance) })}</span>
          </div>
        </div>
        <span className={`num font-mono text-xs ${risk.period_return_pct >= 0 ? "text-up" : "text-down"}`}>
          {risk.period_return_pct >= 0 ? "+" : ""}
          {risk.period_return_pct.toFixed(1)}% {t("over period")}
        </span>
      </div>
      <MetricCards risk={risk} compact />
      <div className="mt-2.5">
        <Diversification risk={risk} />
      </div>
      <p className="mt-2 text-[10px] text-slate-500">
        {risk.start_date} → {risk.end_date} · {risk.source} · {t("past performance does not predict the future")}
      </p>
    </div>
  );
}
