import { useEffect, useRef, useState } from "react";
import Icon from "../Icon";
import { formatMoney } from "../../format";

/*
 * A static, interactive preview of the product. Everything here is sample data in the bundle:
 * no request is made, and every panel has a fixed size, so nothing loads or moves.
 */
const BALANCE = 12480;
const HOLDINGS = [
  { symbol: "BTC", name: "Bitcoin", pct: 45, change: 3.42, color: "#f7931a" },
  { symbol: "ETH", name: "Ethereum", pct: 30, change: 5.18, color: "#8b93f8" },
  { symbol: "SOL", name: "Solana", pct: 15, change: -1.26, color: "#19d88a" },
  { symbol: "USDC", name: "USD Coin", pct: 10, change: 0, color: "#4a90d9" },
];
// Each range ends at today's balance, so switching the range never changes the headline number.
// The last point then drifts with useDrift()
const RANGES = {
  "1W": { unit: "Day", values: [11912, 12040, 11870, 12105, 12260, 12190, 12355, 12480] },
  "1M": { unit: "Day", values: [11240, 11410, 11305, 11120, 11370, 11620, 11540, 11790, 11905, 11760, 11980, 12150, 12060, 12290, 12210, 12480] },
  "3M": { unit: "Week", values: [10150, 10420, 10980, 10710, 10330, 10890, 11460, 11240, 11680, 11530, 11940, 12190, 12480] },
};
const W = 600;
const H = 170;

/** The sample balance drifts a little every two seconds, like a live price. Still for "reduce motion". */
function useDrift(running) {
  const [value, setValue] = useState(BALANCE);
  const now = useRef(BALANCE);
  useEffect(() => {
    if (!running || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return undefined;
    let frame;
    const drift = () => {
      const from = now.current;
      const to = BALANCE - 110 + Math.random() * 210;
      const start = performance.now();
      const step = (t) => {
        const p = Math.min(Math.max((t - start) / 1200, 0), 1);
        now.current = from + (to - from) * p * p * (3 - 2 * p);
        setValue(now.current);
        if (p < 1) frame = requestAnimationFrame(step);
      };
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(step);
    };
    const id = setInterval(drift, 2000);
    return () => {
      clearInterval(id);
      cancelAnimationFrame(frame);
    };
  }, [running]);
  return value;
}

function Chart({ range, balance, hover, setHover }) {
  const { unit } = RANGES[range];
  const history = RANGES[range].values;
  const values = [...history.slice(0, -1), balance];
  const min = Math.min(...history) - 120;
  const max = Math.max(...history) + 120;
  const x = (i) => (i / (values.length - 1)) * W;
  const y = (v) => H - ((v - min) / (max - min)) * H;
  const line = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const i = Math.min(hover ?? values.length - 1, values.length - 1);
  const ago = values.length - 1 - i;
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    setHover(Math.round(Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * (values.length - 1)));
  };
  return (
    <div>
      <div className="relative h-[130px] touch-pan-y sm:h-[170px]" onPointerMove={move} onPointerLeave={() => setHover(null)}>
        <svg key={range} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="chart-draw h-full w-full overflow-visible" role="img"
          aria-label={`Sample portfolio value over ${range}`}>
          {[0.25, 0.5, 0.75].map((g) => (
            <line key={g} x1="0" x2={W} y1={H * g} y2={H * g} stroke="rgb(255 255 255 / 0.06)" vectorEffect="non-scaling-stroke" />
          ))}
          <polygon points={`0,${H} ${line} ${W},${H}`} className="fill-up/10" />
          <polyline points={line} fill="none" className="stroke-up" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        </svg>
        <span aria-hidden="true" className={`absolute inset-y-0 w-px bg-white/25 transition-opacity ${hover == null ? "opacity-0" : ""}`}
          style={{ left: `${(x(i) / W) * 100}%` }} />
        <span aria-hidden="true" className="absolute h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-up"
          style={{ left: `${(x(i) / W) * 100}%`, top: `${(y(values[i]) / H) * 100}%` }} />
      </div>
      <p className="mt-2 flex justify-between font-mono text-[11px] text-slate-400">
        <span>{ago === 0 ? "Today" : `${ago} ${unit.toLowerCase()}${ago > 1 ? "s" : ""} ago`}</span>
        <span className="text-slate-200">{formatMoney(values[i])}</span>
      </p>
    </div>
  );
}

function Overview({ active }) {
  const [range, setRange] = useState("1M");
  const [focus, setFocus] = useState(null);
  const [hover, setHover] = useState(null);
  const balance = useDrift(active && hover == null); // holds still while someone reads a point
  const { values } = RANGES[range];
  const gain = balance - values[0];
  return (
    <div className="grid h-full lg:grid-cols-[1.55fr_1fr]">
      <div className="p-4 sm:p-6">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs text-slate-400">Portfolio value</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight text-white sm:text-[32px] sm:leading-9">{formatMoney(balance)}</p>
            <p className="mt-1 font-mono text-xs text-up">+{formatMoney(gain)} (+{((gain / values[0]) * 100).toFixed(2)}%)</p>
          </div>
          <div className="flex rounded-md border border-line p-0.5" role="group" aria-label="Chart range">
            {Object.keys(RANGES).map((r) => (
              <button key={r} type="button" onClick={() => setRange(r)} aria-pressed={range === r}
                className={`rounded px-2.5 py-1 font-mono text-[11px] transition-colors ${range === r ? "bg-white/10 text-white" : "text-slate-400 hover:text-white"}`}>
                {r}
              </button>
            ))}
          </div>
        </div>
        <div className="mt-5"><Chart range={range} balance={balance} hover={hover} setHover={setHover} /></div>
        <div className="mt-5 hidden border-t border-line pt-4 sm:block">
          <p className="text-xs font-medium text-accent">Today's insight</p>
          <p className="mt-1 text-sm leading-relaxed text-slate-300">
            Ethereum led your portfolio today while sentiment stayed cautious. Solana slipped, so your spread across assets did its job.
          </p>
        </div>
      </div>
      <div className="border-t border-line p-4 sm:p-6 lg:border-t-0 lg:border-l">
        <div className="flex h-1.5 gap-0.5 overflow-hidden rounded-full" aria-hidden="true">
          {HOLDINGS.map((h) => (
            <span key={h.symbol} className="transition-opacity" style={{ width: `${h.pct}%`, background: h.color, opacity: focus && focus !== h.symbol ? 0.25 : 1 }} />
          ))}
        </div>
        <ul className="mt-3" onPointerLeave={() => setFocus(null)}>
          {HOLDINGS.map((h) => (
            <li key={h.symbol} onPointerEnter={() => setFocus(h.symbol)}
              className={`-mx-2 flex items-center gap-3 rounded-md px-2 py-2.5 transition-colors ${focus === h.symbol ? "bg-white/[0.04]" : ""}`}>
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: h.color }} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium text-white">{h.name}</span>
                <span className="block font-mono text-[11px] text-slate-400">{h.pct}%</span>
              </span>
              <span className="text-right font-mono">
                <span className="block text-sm text-white">{formatMoney((balance * h.pct) / 100)}</span>
                <span className={`block text-[11px] ${h.change > 0 ? "text-up" : h.change < 0 ? "text-down" : "text-slate-400"}`}>
                  {h.change > 0 ? "+" : ""}{h.change.toFixed(2)}%
                </span>
              </span>
            </li>
          ))}
        </ul>
        <div className="mt-3 hidden items-center justify-between border-t border-line pt-4 sm:flex">
          <span className="text-xs text-slate-400">Market sentiment</span>
          <span className="font-mono text-xs text-amber-300">38 Fear</span>
        </div>
      </div>
    </div>
  );
}

const Step = ({ children }) => (
  <span className="inline-flex items-center gap-1.5 rounded border border-line bg-obsidian px-2 py-1 font-mono text-[11px] text-slate-300">
    <Icon name="check" className="h-3 w-3 text-up" /> {children}
  </span>
);
const Ask = ({ children, ...p }) => (
  <p {...p} className="ml-auto w-fit max-w-[85%] rounded-xl rounded-ee-sm border border-line bg-surface-2 px-3.5 py-2 text-sm text-slate-100">{children}</p>
);

function Advisor() {
  return (
    <div className="mx-auto flex h-full max-w-2xl flex-col justify-center gap-5 p-4 sm:p-6">
      <div className="space-y-3">
        <Ask>Is my portfolio too risky?</Ask>
        <div className="flex flex-wrap gap-1.5"><Step>Checked CoinGecko</Step><Step>Ran quant.py</Step></div>
        <p className="text-sm leading-relaxed text-slate-300">
          It fits a medium-risk plan. Bitcoin and Ethereum make up <b className="font-semibold text-white">75%</b>, and USDC softens the drops.
          Solana is the part that moves the most.
        </p>
      </div>
      <div className="space-y-3" dir="rtl" lang="he">
        <Ask>מה זה מדד הפחד והחמדנות?</Ask>
        <p className="text-sm leading-relaxed text-slate-300">
          מספר בין 0 ל-100 שמראה את מצב הרוח בשוק. ציון של <b className="font-semibold text-white">38</b> אומר שרוב המשקיעים זהירים כרגע.
        </p>
      </div>
    </div>
  );
}

const TABS = [["overview", "Overview", Overview], ["advisor", "Advisor", Advisor]];

export default function DashboardMockup() {
  const [tab, setTab] = useState("overview");
  return (
    <div className="mockup-stage">
      <div className="mockup overflow-hidden rounded-xl border border-line-strong bg-surface text-left shadow-2xl shadow-black/70">
        <div className="flex h-11 items-center gap-4 border-b border-line bg-surface-2 px-4">
          <span className="hidden gap-1.5 sm:flex" aria-hidden="true">
            {[0, 1, 2].map((d) => <span key={d} className="h-2.5 w-2.5 rounded-full bg-white/15" />)}
          </span>
          <div className="flex h-full gap-1" role="tablist" aria-label="Product preview">
            {TABS.map(([id, label]) => (
              <button key={id} type="button" role="tab" id={`mock-tab-${id}`} aria-controls={`mock-${id}`} aria-selected={tab === id} onClick={() => setTab(id)}
                className={`border-b-2 px-3 text-[13px] font-medium transition-colors ${tab === id ? "border-accent text-white" : "border-transparent text-slate-400 hover:text-white"}`}>
                {label}
              </button>
            ))}
          </div>
          <span className="ml-auto text-[11px] text-slate-400">Sample data</span>
        </div>
        {/* Both panels share one grid cell, so the frame keeps its height when the tab changes */}
        <div className="grid">
          {TABS.map(([id, , Panel]) => (
            <div key={id} id={`mock-${id}`} role="tabpanel" aria-labelledby={`mock-tab-${id}`}
              className={`col-start-1 row-start-1 min-w-0 transition-opacity duration-200 ${tab === id ? "" : "invisible opacity-0"}`}>
              <Panel active={tab === id} />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
