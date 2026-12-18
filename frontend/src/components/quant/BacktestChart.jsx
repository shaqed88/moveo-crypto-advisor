import { locale, t } from "../../i18n.jsx";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatMoney } from "../../format";

const SERIES = [
  { key: "lump_sum_value", name: "All at once (day 1)", color: "#22d3ee" },
  { key: "dca_value", name: "Monthly (incl. cash not yet invested)", color: "#818cf8" },
  { key: "total_invested", name: "Invested so far (monthly)", color: "#64748b", dashed: true },
];

const shortDate = (d) => new Date(d + "T00:00:00Z").toLocaleDateString(locale(), { month: "short", day: "numeric", timeZone: "UTC" });
const axisUsd = (v) => (v >= 1000 ? `$${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k` : `$${Math.round(v)}`);

function TipBox({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-line-strong bg-obsidian/95 px-3 py-2 text-xs shadow-xl">
      <div className="mb-1 text-slate-500">{shortDate(label)}</div>
      {payload.map((p) => (
        <div key={p.dataKey} className="num flex items-center justify-between gap-4">
          <span style={{ color: p.color }}>{t(SERIES.find((s) => s.key === p.dataKey)?.name || "").split(" (")[0]}</span>
          <span className="font-mono text-white">{formatMoney(p.value)}</span>
        </div>
      ))}
    </div>
  );
}

function Result({ label, r, win, color }) {
  return (
    <div className={`rounded-xl border p-3 ${win ? "border-up/40 bg-up/[0.06]" : "border-line bg-surface-2"}`}>
      <div className="flex items-center justify-between text-[11px]">
        <span className="font-medium" style={{ color }}>
          {label}
        </span>
        {win && <span className="rounded-full bg-up/15 px-1.5 py-0.5 text-[10px] font-semibold text-up">{t("WINNER")}</span>}
      </div>
      <div className="num mt-1 font-mono text-lg font-semibold text-white">{formatMoney(r.final_value_usd)}</div>
      <div className="num text-[11px] text-slate-500">
        <span className={r.return_pct >= 0 ? "text-up" : "text-down"}>
          {r.return_pct >= 0 ? "+" : ""}
          {r.return_pct.toFixed(2)}%
        </span>{" "}
        · {t("max drawdown")} {r.max_drawdown_pct.toFixed(1)}%
      </div>
    </div>
  );
}

/** Dual-line historical backtest: lump sum vs. DCA on real CoinGecko daily closes. */
export default function BacktestChart({ backtest: bt, height = 260 }) {
  return (
    <div>
      <div className="grid grid-cols-2 gap-2.5">
        <Result label={t("All at once")} r={bt.lump_sum} win={bt.winner === "lump_sum"} color={SERIES[0].color} />
        <Result label={`${t("Monthly")} · ${bt.number_of_buys} × ${formatMoney(bt.amount_per_buy_usd)}`} r={bt.dca} win={bt.winner === "dca"} color={SERIES[1].color} />
      </div>
      <div className="mt-3" dir="ltr" style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={bt.points} margin={{ top: 6, right: 6, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
            <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} minTickGap={40} />
            <YAxis domain={["auto", "auto"]} tickFormatter={axisUsd} tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} width={44} />
            <Tooltip content={<TipBox />} cursor={{ stroke: "rgba(255,255,255,0.2)" }} />
            <Legend iconType="plainline" wrapperStyle={{ fontSize: 11, color: "#94a3b8", paddingTop: 6 }} />
            {SERIES.map((s) => (
              <Line
                key={s.key}
                dataKey={s.key}
                name={t(s.name)}
                stroke={s.color}
                strokeWidth={s.dashed ? 1.5 : 2}
                strokeDasharray={s.dashed ? "4 4" : undefined}
                type={s.dashed ? "stepAfter" : "monotone"}
                dot={false}
                animationDuration={900}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-[10px] text-slate-600">
        {bt.start_date} → {bt.end_date} · {t(bt.frequency === "monthly" ? "monthly buys" : "buys every 2 weeks")} · {t(bt.note)}
      </p>
    </div>
  );
}

export function BacktestWidget({ backtest }) {
  return (
    <div className="card mb-4 p-4">
      <div className="mb-3 text-[11px] tracking-wide text-slate-500 uppercase">
        {t("Backtest")} · {formatMoney(backtest.investment_amount_usd)} · {t("{risk}-risk portfolio", { risk: t(backtest.risk_tolerance) })} ·{" "}
        {t("{n} days", { n: backtest.window_days })}
      </div>
      <BacktestChart backtest={backtest} height={200} />
    </div>
  );
}
