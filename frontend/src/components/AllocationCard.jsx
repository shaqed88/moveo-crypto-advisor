import { formatMoney, formatQty, formatUsd } from "../format";

const COLORS = {
  BTC: "#F7931A",
  ETH: "#6366F1",
  SOL: "#22D3EE",
  USDC: "#64748B",
};

const RISK_BADGE = {
  low: "border-up/30 bg-up/10 text-up",
  medium: "border-amber-400/30 bg-amber-400/10 text-amber-300",
  high: "border-down/30 bg-down/10 text-down",
};

/** Visual allocation produced by the deterministic calculator (not the LLM). */
export default function AllocationCard({ allocation }) {
  const { lines, investment_amount_usd: total, risk_tolerance: risk } = allocation;
  return (
    <div className="card mb-4 overflow-hidden">
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <div>
          <div className="text-[11px] uppercase tracking-wide text-slate-500">Model allocation</div>
          <div className="num font-mono text-lg font-semibold text-white">{formatMoney(total)}</div>
        </div>
        <span className={`rounded-full border px-2.5 py-1 text-[11px] font-medium capitalize ${RISK_BADGE[risk]}`}>
          {risk} risk
        </span>
      </div>

      <div className="px-4 pt-4">
        <div className="flex h-3 overflow-hidden rounded-full bg-white/5">
          {lines.map((l) => (
            <div
              key={l.symbol}
              title={`${l.symbol} ${l.percent}%`}
              style={{ width: `${l.percent}%`, background: COLORS[l.symbol] || "#94A3B8" }}
              className="h-full border-r border-obsidian last:border-r-0"
            />
          ))}
        </div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-400">
          {lines.map((l) => (
            <span key={l.symbol} className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-sm" style={{ background: COLORS[l.symbol] || "#94A3B8" }} />
              {l.symbol} <span className="num text-slate-200">{l.percent}%</span>
            </span>
          ))}
        </div>
      </div>

      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm num">
          <thead>
            <tr className="border-y border-line bg-surface-2 text-left text-[11px] uppercase tracking-wide text-slate-500">
              <th className="px-4 py-2 font-medium">Asset</th>
              <th className="px-3 py-2 text-right font-medium">Weight</th>
              <th className="px-3 py-2 text-right font-medium">Amount</th>
              <th className="px-3 py-2 text-right font-medium">Price</th>
              <th className="px-4 py-2 text-right font-medium">Quantity</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((l) => (
              <tr key={l.symbol} className="border-b border-line last:border-b-0">
                <td className="px-4 py-2.5">
                  <div className="font-semibold text-white">{l.symbol}</div>
                  <div className="text-[11px] text-slate-500">{l.role}</div>
                </td>
                <td className="px-3 py-2.5 text-right font-mono text-slate-300">{l.percent}%</td>
                <td className="px-3 py-2.5 text-right font-mono text-white">{formatMoney(l.usd)}</td>
                <td className="px-3 py-2.5 text-right font-mono text-slate-400">{formatUsd(l.price_usd)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-slate-300">{formatQty(l.quantity)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {allocation.dca && (
        <div className="border-t border-line px-4 py-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div className="text-[11px] uppercase tracking-wide text-slate-500">
              Monthly DCA plan · {allocation.dca.months} months
            </div>
            <div className="num font-mono text-sm text-white">
              {formatMoney(allocation.dca.monthly_usd)} <span className="text-slate-500">/ month</span>
            </div>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            {allocation.dca.lines.map((d) => (
              <span key={d.symbol} className="num rounded-md border border-line bg-surface-2 px-2 py-1 font-mono text-[11px] text-slate-300">
                <span className="font-sans font-semibold text-white">{d.symbol}</span> {formatMoney(d.monthly_usd)}
              </span>
            ))}
          </div>
          {allocation.dca.final_month_usd !== allocation.dca.monthly_usd && (
            <p className="mt-2 text-[11px] text-slate-500">
              Final month: {formatMoney(allocation.dca.final_month_usd)} (absorbs cent rounding, so the total is exact).
              Quantities above are at today's prices. Each monthly buy uses that month's price.
            </p>
          )}
        </div>
      )}

      <div className="border-t border-line px-4 py-2.5 text-[11px] text-slate-500">
        Live prices: {allocation.prices_source} · {allocation.fetched_at} · computed by a deterministic calculator
      </div>
    </div>
  );
}
