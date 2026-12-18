import { useEffect, useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getCoinChart } from "../../api";
import { changeClass, formatPct, formatUsd } from "../../format";
import { locale, t } from "../../i18n.jsx";

const RANGES = [7, 30, 90];

const axisPrice = (v) =>
  v >= 1000 ? `$${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k` : v >= 1 ? `$${v.toFixed(v >= 100 ? 0 : 2)}` : `$${v.toPrecision(2)}`;

function fmtTime(ts, days) {
  const d = new Date(ts);
  return days <= 7
    ? d.toLocaleDateString(locale(), { weekday: "short", hour: "2-digit" })
    : d.toLocaleDateString(locale(), { month: "short", day: "numeric" });
}

function TipBox({ active, payload, days }) {
  const p = active && payload?.[0]?.payload;
  if (!p) return null;
  return (
    <div className="rounded-lg border border-line-strong bg-obsidian/95 px-3 py-2 text-xs shadow-xl">
      <div className="text-slate-500">{new Date(p.t).toLocaleString(locale(), days <= 30 ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" })}</div>
      <div className="num mt-0.5 font-semibold text-white">{formatUsd(p.price)}</div>
    </div>
  );
}

function Stat({ label, value, className = "text-white" }) {
  return (
    <div>
      <div className="text-[10px] tracking-wide text-slate-500 uppercase">{label}</div>
      <div className={`num font-mono text-sm font-semibold ${className}`}>{value}</div>
    </div>
  );
}

/** Interactive area chart for one coin, 7D / 30D / 90D, from /api/coins/{id}/chart. */
export default function PriceChart({ coin, onAsk }) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!coin) return;
    let alive = true;
    setData(null);
    setError(null);
    getCoinChart(coin.id, days)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [coin?.id, days]); // eslint-disable-line react-hooks/exhaustive-deps

  const up = (data?.change_pct ?? 0) >= 0;
  const color = up ? "#10b981" : "#ef4444";
  const gid = `pc-${coin?.id}`;

  return (
    <div className="card flex h-full flex-col p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          {coin?.image && <img src={coin.image} alt="" className="h-8 w-8 rounded-full" />}
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold text-white">
              {coin?.name} <span className="text-slate-500">{coin?.symbol}</span>
            </div>
            <div className="num font-mono text-xl font-semibold text-white">{formatUsd(data?.last_usd ?? coin?.price_usd)}</div>
          </div>
        </div>
        <div className="flex shrink-0 rounded-lg border border-line bg-surface-2 p-0.5">
          {RANGES.map((r) => (
            <button
              key={r}
              onClick={() => setDays(r)}
              className={`rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${days === r ? "bg-white/10 text-white" : "text-slate-500 hover:text-slate-300"}`}
            >
              {r}D
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 h-[220px] flex-1 sm:h-[250px]">
        {error ? (
          <div className="grid h-full place-items-center text-center text-xs text-red-300">{error}</div>
        ) : !data ? (
          <div className="h-full animate-pulse rounded-lg bg-white/[0.03]" />
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.points} margin={{ top: 6, right: 4, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={color} stopOpacity={0.35} />
                  <stop offset="100%" stopColor={color} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
              <XAxis
                dataKey="t"
                type="number"
                domain={["dataMin", "dataMax"]}
                tickFormatter={(t) => fmtTime(t, days)}
                tick={{ fill: "#64748b", fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                minTickGap={40}
              />
              <YAxis
                domain={["auto", "auto"]}
                tickFormatter={axisPrice}
                tick={{ fill: "#64748b", fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                width={48}
              />
              <Tooltip content={<TipBox days={days} />} cursor={{ stroke: "rgba(255,255,255,0.2)" }} />
              <Area type="monotone" dataKey="price" stroke={color} strokeWidth={2} fill={`url(#${gid})`} animationDuration={600} />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>

      <div className="mt-3 grid grid-cols-4 gap-2 border-t border-line pt-3">
        <Stat label={t("{n}D change", { n: days })} value={formatPct(data?.change_pct)} className={changeClass(data?.change_pct)} />
        <Stat label={t("{n}D high", { n: days })} value={formatUsd(data?.high_usd)} />
        <Stat label={t("{n}D low", { n: days })} value={formatUsd(data?.low_usd)} />
        <Stat label={t("Max drawdown")} value={data ? `${data.max_drawdown_pct.toFixed(1)}%` : "—"} className="text-down" />
      </div>
      {onAsk && data && (
        <button
          onClick={() =>
            onAsk(
              t("{name} ({symbol}) moved {pct} over the last {days} days (high {high}, low {low}, max drawdown {dd}%). What's behind this move, and what are the key risks now?", {
                name: coin.name, symbol: coin.symbol, pct: formatPct(data.change_pct), days,
                high: formatUsd(data.high_usd), low: formatUsd(data.low_usd), dd: data.max_drawdown_pct,
              }),
            )
          }
          className="mt-3 self-start text-[11px] font-medium text-accent hover:underline"
        >
          ✦ {t("Ask AI about this {n}-day move", { n: days })}
        </button>
      )}
    </div>
  );
}
