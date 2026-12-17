export function formatUsd(n, { compactCents = false } = {}) {
  if (n == null) return "—";
  const digits = n >= 1000 && !compactCents ? 0 : n >= 1 ? 2 : n >= 0.01 ? 4 : 8;
  return "$" + n.toLocaleString("en-US", { minimumFractionDigits: Math.min(digits, 2), maximumFractionDigits: digits });
}

export function formatMoney(n) {
  if (n == null) return "—";
  return "$" + n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function formatCompactUsd(n) {
  if (n == null) return "—";
  const units = [
    [1e12, "T"],
    [1e9, "B"],
    [1e6, "M"],
    [1e3, "K"],
  ];
  for (const [v, s] of units) if (n >= v) return `$${(n / v).toFixed(2)}${s}`;
  return `$${n.toFixed(0)}`;
}

export function formatPct(n) {
  if (n == null) return "—";
  return `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;
}

export function formatQty(n) {
  if (n == null) return "—";
  const digits = n >= 100 ? 2 : n >= 1 ? 4 : 6;
  return n.toLocaleString("en-US", { maximumFractionDigits: digits });
}

// "2026-12-16 04:34 UTC" -> "2h ago"
export function timeAgo(utcString) {
  const t = Date.parse(utcString.replace(" UTC", "Z").replace(" ", "T"));
  if (Number.isNaN(t)) return utcString;
  const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.round(mins / 60);
  return hrs < 48 ? `${hrs}h ago` : `${Math.round(hrs / 24)}d ago`;
}

export const changeClass = (n) => (n == null ? "text-slate-400" : n >= 0 ? "text-up" : "text-down");
