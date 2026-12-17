import { timeAgo } from "../format";

/** Clickable source chips for the news the agent read this turn. */
export default function NewsChips({ articles }) {
  if (!articles?.length) return null;
  return (
    <div className="mt-4">
      <div className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-500">Sources</div>
      <div className="flex flex-wrap gap-2">
        {articles.map((a, i) => (
          <a
            key={a.url || i}
            href={a.url}
            target="_blank"
            rel="noreferrer"
            title={a.summary}
            className="group flex max-w-[300px] items-center gap-2 rounded-lg border border-line bg-surface-2 px-2.5 py-1.5 transition hover:border-accent/40"
          >
            <span className="grid h-5 w-5 shrink-0 place-items-center rounded bg-white/5 text-[10px] font-semibold text-slate-400 num">
              {i + 1}
            </span>
            <span className="min-w-0">
              <span className="block truncate text-xs text-slate-200 group-hover:text-white">{a.title}</span>
              <span className="block text-[10px] text-slate-500">
                {a.source} · {timeAgo(a.published_at)}
              </span>
            </span>
          </a>
        ))}
      </div>
    </div>
  );
}
