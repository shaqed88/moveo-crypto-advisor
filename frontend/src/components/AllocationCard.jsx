import { formatMoney, formatQty, formatUsd } from "../format";
import { ltr, t } from "../i18n.jsx";
import Tip from "./Tip";

const COLORS = {
  BTC: "#F7931A",
  ETH: "#6366F1",
  SOL: "#22D3EE",
  USDC: "#64748B",
};

const NAMES = { BTC: "Bitcoin", ETH: "Ethereum", SOL: "Solana", USDC: "USD Coin" };

// Plain words for each coin's job, instead of the server's technical "role" text
const PLAIN_ROLE = {
  BTC: "The biggest and oldest coin. The steady core.",
  ETH: "Runs most crypto apps. The second core coin.",
  SOL: "A younger, faster network. Higher risk, more growth.",
  USDC: "A digital dollar: stays at $1 and cushions drops.",
};

const RISK_BADGE = {
  low: "border-up/30 bg-up/10 text-up",
  medium: "border-amber-400/30 bg-amber-400/10 text-amber-300",
  high: "border-down/30 bg-down/10 text-down",
};
const RISK_NAME = { low: "Low risk", medium: "Medium risk", high: "High risk" };

/** Visual allocation from the fixed formula on the server (not the AI). Dollar amounts lead. */
export default function AllocationCard({ allocation }) {
  const { lines, investment_amount_usd: total, risk_tolerance: risk } = allocation;
  return (
    <div className="card mb-4 overflow-hidden">
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <div>
          <div className="text-[11px] text-slate-500">{t("Suggested split")}</div>
          <div className="num font-mono text-lg font-semibold text-white">{formatMoney(total)}</div>
        </div>
        <span className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${RISK_BADGE[risk]}`}>{t(RISK_NAME[risk])}</span>
      </div>

      <div className="px-4 pt-4">
        <div dir="ltr" className="flex h-3 overflow-hidden rounded-full bg-white/5">
          {lines.map((l) => (
            <div
              key={l.symbol}
              title={`${t(NAMES[l.symbol] || l.symbol)} ${l.percent}%`}
              style={{ width: `${l.percent}%`, background: COLORS[l.symbol] || "#94A3B8" }}
              className="h-full border-e border-obsidian last:border-e-0"
            />
          ))}
        </div>
      </div>

      <ul className="mt-3 divide-y divide-line border-t border-line">
        {lines.map((l) => (
          <li key={l.symbol} className="flex items-start gap-3 px-4 py-3">
            <span className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: COLORS[l.symbol] || "#94A3B8" }} />
            <div className="min-w-0 flex-1">
              <div className="text-sm font-semibold text-white">
                {t(NAMES[l.symbol] || l.symbol)} <span className="font-normal text-slate-500">({l.symbol})</span>
              </div>
              <div className="text-xs text-slate-400">{PLAIN_ROLE[l.symbol] ? t(PLAIN_ROLE[l.symbol]) : l.role}</div>
              <div className="num mt-0.5 font-mono text-[11px] text-slate-500">
                {ltr(`${formatQty(l.quantity)} ${l.symbol}`)} {t("at {price}", { price: formatUsd(l.price_usd) })}
              </div>
            </div>
            <div className="num shrink-0 text-end">
              <div className="font-mono text-base font-semibold text-white">{formatMoney(l.usd)}</div>
              <div className="font-mono text-[11px] text-slate-500">{ltr(`${l.percent}%`)}</div>
            </div>
          </li>
        ))}
      </ul>

      {allocation.dca && (
        <div className="border-t border-line px-4 py-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs text-slate-400">
              {t("Monthly plan · {n} months", { n: allocation.dca.months })}
              <Tip label={t("Investing monthly")}>{t("Also called DCA (dollar-cost averaging): the same amount every month, so you never buy everything at a high price.")}</Tip>
            </div>
            <div className="num font-mono text-sm text-white">
              {formatMoney(allocation.dca.monthly_usd)} <span className="text-slate-500">{t("/ month")}</span>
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
              {t("Last month: {amount}, so the total comes out exact to the cent. Coin amounts use today's prices.", {
                amount: formatMoney(allocation.dca.final_month_usd),
              })}
            </p>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-x-1.5 border-t border-line px-4 py-2.5 text-[11px] text-slate-400">
        <span className="live-dot h-1.5 w-1.5 rounded-full bg-up" aria-hidden="true" />
        <span>{t("Live data")}</span>
        <span className="text-slate-500">
          · {allocation.prices_source} · {allocation.fetched_at} · {t("calculated by a fixed formula, not by AI")}
        </span>
      </div>
    </div>
  );
}
