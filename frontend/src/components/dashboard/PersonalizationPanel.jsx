import { t } from "../../i18n.jsx";
import { useEffect, useRef, useState } from "react";
import Icon from "../Icon";

function Bars({ title, rows }) {
  if (!rows?.length) return null;
  return (
    <div>
      <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">{title}</p>
      <ul className="space-y-1.5">
        {rows.slice(0, 6).map((r) => {
          const pct = Math.round(r.score * 100);
          return (
            <li key={r.name} className="num grid grid-cols-[5.5rem_1fr_2.5rem] items-center gap-2 text-xs">
              <span className="truncate text-slate-300" title={r.name}>{r.name}</span>
              <span className="relative h-1.5 overflow-hidden rounded-full bg-white/5">
                <span className="absolute inset-y-0 left-1/2 w-px bg-white/20" />
                <span className={`absolute inset-y-0 rounded-full ${pct >= 50 ? "left-1/2 bg-up" : "bg-down"}`}
                  style={pct >= 50 ? { width: `${pct - 50}%` } : { left: `${pct}%`, width: `${50 - pct}%` }} />
              </span>
              <span className={`text-end font-mono ${pct >= 50 ? "text-up" : "text-red-300"}`}>{pct}%</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Header badge + drawer: what the Thompson-sampling feedback engine has learned from my votes. */
export default function PersonalizationPanel({ affinity }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => !ref.current?.contains(e.target) && setOpen(false);
    const esc = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => (document.removeEventListener("mousedown", close), document.removeEventListener("keydown", esc));
  }, [open]);

  const n = affinity?.signals_processed ?? 0;
  const liked = [...(affinity?.liked_coins || []), ...(affinity?.liked_topics || [])].slice(0, 2).map((r) => r.name);
  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="inline-flex items-center gap-2 rounded-full border border-accent-2/40 bg-accent-2/10 px-3 py-1.5 text-xs text-indigo-100 transition hover:bg-accent-2/20">
        <Icon name="target" className="h-3.5 w-3.5 text-indigo-300" />
        {t("What you like")}
        <span className="num rounded-full bg-black/30 px-1.5 font-mono text-[10px] text-slate-300">{t("{n} votes", { n })}</span>
      </button>
      {open && (
        <div className="absolute end-0 z-30 mt-2 w-[min(22rem,calc(100vw-2rem))] rounded-xl border border-line-strong bg-[#0B1120]/95 p-4 shadow-2xl backdrop-blur-xl">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="text-sm font-semibold text-white">{t("What I learned from your votes")}</p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                {n === 0 ? t("Vote 👍 / 👎 on news, prices, the insight or memes to start.") :
                  liked.length ? t("Leaning toward: {list}", { list: liked.join(", ") }) : t("{n} votes so far", { n })}
              </p>
            </div>
            <span className="live-dot mt-1 h-2 w-2 rounded-full bg-up" title={t("Updates on every vote")} />
          </div>
          <div className="mt-4 space-y-4">
            <Bars title={t("Coins")} rows={affinity?.coin_scores} />
            <Bars title={t("Topics")} rows={affinity?.topic_scores} />
            <Bars title={t("Sections")} rows={affinity?.section_scores} />
          </div>
          <p className="mt-4 border-t border-line pt-3 text-[10px] leading-relaxed text-slate-500">
            {t("Each coin and topic keeps a score from your 👍 and 👎 (a Beta belief). News and memes are ranked from these scores (Thompson sampling), and {pct}% of picks are random, so you never get stuck seeing only one kind of thing.", { pct: Math.round((affinity?.exploration_rate ?? 0.15) * 100) })}
          </p>
        </div>
      )}
    </div>
  );
}
