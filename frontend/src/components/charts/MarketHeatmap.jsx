import { ResponsiveContainer, Tooltip, Treemap } from "recharts";
import { formatCompactUsd, formatPct, formatUsd } from "../../format";

/** 24h change -> color. Slate at 0%, full emerald / crimson at +-6% or more. */
export function heatColor(change) {
  const c = change ?? 0;
  const t = 0.18 + 0.82 * Math.min(Math.abs(c) / 6, 1);
  const from = [30, 41, 59]; // slate-800
  const to = c >= 0 ? [16, 185, 129] : [220, 38, 38];
  const [r, g, b] = from.map((f, i) => Math.round(f + (to[i] - f) * t));
  return `rgb(${r} ${g} ${b})`;
}

function Tile(props) {
  const { x, y, width, height, depth, symbol, change, id, selectedId, onSelect } = props;
  if (depth !== 1 || width <= 0 || height <= 0) return null;
  const selected = id === selectedId;
  const big = width > 70 && height > 44;
  const fits = width > 34 && height > 22;
  return (
    <g onClick={() => onSelect(id)} style={{ cursor: "pointer" }}>
      <rect
        x={x + 1}
        y={y + 1}
        width={Math.max(width - 2, 0)}
        height={Math.max(height - 2, 0)}
        rx={6}
        fill={heatColor(change)}
        stroke={selected ? "#22d3ee" : "rgba(9,13,22,0.9)"}
        strokeWidth={selected ? 2.5 : 1}
      />
      {fits && (
        <text
          x={x + width / 2}
          y={y + height / 2 + (big ? -4 : 4)}
          textAnchor="middle"
          fill="#fff"
          fontSize={big ? Math.min(22, Math.max(12, width / 7)) : 11}
          fontWeight={600}
        >
          {symbol}
        </text>
      )}
      {big && (
        <text x={x + width / 2} y={y + height / 2 + 14} textAnchor="middle" fill="rgba(255,255,255,0.85)" fontSize={11}>
          {formatPct(change)}
        </text>
      )}
    </g>
  );
}

function TipBox({ active, payload }) {
  const d = active && payload?.[0]?.payload;
  if (!d) return null;
  return (
    <div className="rounded-lg border border-line-strong bg-obsidian/95 px-3 py-2 text-xs shadow-xl">
      <div className="font-semibold text-white">
        {d.name} <span className="text-slate-500">{d.symbol}</span>
      </div>
      <div className="num mt-1 text-slate-300">{formatUsd(d.price)}</div>
      <div className={`num ${d.change >= 0 ? "text-up" : "text-down"}`}>{formatPct(d.change)} 24h</div>
      <div className="num text-slate-500">MCap {formatCompactUsd(d.size)}</div>
    </div>
  );
}

/**
 * Treemap: tile area = market cap, color = 24h change.
 * Area is the real market cap (no log scaling), so Bitcoin's dominance is visible as it is.
 */
export default function MarketHeatmap({ coins, selectedId, onSelect }) {
  const data = coins
    .filter((c) => c.market_cap_usd)
    .map((c) => ({ id: c.id, name: c.name, symbol: c.symbol, size: c.market_cap_usd, change: c.change_24h_pct, price: c.price_usd }));
  return (
    <div className="h-[320px] sm:h-[380px]">
      <ResponsiveContainer width="100%" height="100%">
        <Treemap
          data={data}
          dataKey="size"
          aspectRatio={4 / 3}
          isAnimationActive={false}
          content={<Tile selectedId={selectedId} onSelect={onSelect} />}
        >
          <Tooltip content={<TipBox />} />
        </Treemap>
      </ResponsiveContainer>
    </div>
  );
}
