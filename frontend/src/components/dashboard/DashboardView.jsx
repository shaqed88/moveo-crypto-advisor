import TracePanel from "../TracePanel";
import { useCallback, useEffect, useRef, useState } from "react";
import { getAffinity, getAnomalies, getDailyMeme, getDashboard, getInsight, getMeme, remixMeme, sendVote } from "../../api";
import { changeClass, formatPct, formatUsd, timeAgo } from "../../format";
import { CONTENT_TYPES, investorLabel } from "../../profile";
import Icon from "../Icon";
import CommitteeModal from "../CommitteeModal";
import MemeCard from "./MemeCard";
import PersonalizationPanel from "./PersonalizationPanel";
import VoteButtons from "./VoteButtons";

// Each section and the onboarding content type that asks for it (the insight is for everyone)
const SECTIONS = [
  { id: "news", title: "Market News", icon: "news", wants: "news" },
  { id: "prices", title: "Coin Prices", icon: "chart", wants: "charts" },
  { id: "ai_insight", title: "AI Insight of the Day", icon: "spark", wants: null },
  { id: "meme", title: "Fun Crypto Meme", icon: "smile", wants: "fun" },
];

const voteKey = (section, id) => `${section}:${id}`;
const SENTIMENT_STYLE = {
  Bullish: "bg-up/10 text-up",
  Bearish: "bg-down/10 text-red-300",
  Neutral: "bg-white/5 text-slate-400",
};

function AnomalyBanner({ anomalies, onInvestigate, onCommittee }) {
  const [i, setI] = useState(0);
  if (!anomalies?.length) return null;
  const a = anomalies[i % anomalies.length];
  const up = a.kind === "volume_spike" || a.value > 0;
  return (
    <div className="mt-5 flex flex-wrap items-center gap-3 rounded-xl border border-amber-400/30 bg-amber-400/[0.06] px-4 py-3" role="status">
      <span className="relative flex h-2.5 w-2.5 shrink-0">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-400 opacity-60" />
        <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-amber-400" />
      </span>
      <div className="min-w-0 flex-1 basis-56">
        <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-amber-300">
          Hot signal · live market anomaly{anomalies.length > 1 ? ` · ${(i % anomalies.length) + 1} of ${anomalies.length}` : ""}
        </p>
        <p className="mt-0.5 text-sm text-slate-200">
          <span className={`font-semibold ${up ? "text-up" : "text-red-300"}`}>{a.symbol}</span> · {a.message}
          <span className="num ml-1 font-mono text-[11px] text-slate-500">z = {a.z_score}</span>
        </p>
        {a.explanation && (
          <p className="mt-1.5 border-l-2 border-amber-400/40 pl-2.5 text-[13px] leading-relaxed text-slate-300">
            <span className="mr-1 font-mono text-[10px] uppercase tracking-wider text-amber-300/80">Why?</span>
            {a.explanation}
            <span className="ml-1.5 font-mono text-[10px] text-slate-500">· {a.explanation_model}</span>
          </p>
        )}
        {a.related_news?.length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {a.related_news.slice(0, 3).map((n) => (
              <a key={n.url} href={n.url} target="_blank" rel="noopener noreferrer" title={n.title}
                className="max-w-[16rem] truncate rounded-full border border-line px-2 py-0.5 text-[11px] text-slate-400 hover:border-line-strong hover:text-white">
                {n.source} ↗ {n.title}
              </a>
            ))}
          </div>
        )}
      </div>
      <div className="flex max-w-full flex-wrap gap-2">
        {anomalies.length > 1 && (
          <button onClick={() => setI((n) => n + 1)} className="rounded-lg border border-line px-2.5 py-1.5 text-xs text-slate-300 hover:text-white">
            Next
          </button>
        )}
        <button onClick={() => onCommittee(a.symbol)}
          className="rounded-lg border border-line px-2.5 py-1.5 text-xs text-slate-300 hover:border-line-strong hover:text-white">
          Committee
        </button>
        <button onClick={() => onInvestigate(a)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-400/20">
          <Icon name="search" className="h-3.5 w-3.5" /> Investigate with AI
        </button>
      </div>
    </div>
  );
}

function Sparkline({ points, up }) {
  if (!points?.length) return null;
  const min = Math.min(...points);
  const span = Math.max(...points) - min || 1;
  const d = points.map((p, i) => `${((i / (points.length - 1)) * 100).toFixed(1)},${(28 - ((p - min) / span) * 26).toFixed(1)}`);
  return (
    <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="h-8 w-24" aria-hidden="true">
      <polyline points={d.join(" ")} fill="none" strokeWidth="1.6" vectorEffect="non-scaling-stroke"
        className={up ? "stroke-up" : "stroke-down"} />
    </svg>
  );
}

function Card({ section, forYou, actions, children }) {
  return (
    <section className="card flex min-h-[320px] flex-col p-5" aria-labelledby={`dash-${section.id}`}>
      <header className="mb-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="flex items-center gap-2.5">
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-white/5 text-accent">
            <Icon name={section.icon} className="h-4 w-4" />
          </span>
          <h2 id={`dash-${section.id}`} className="whitespace-nowrap text-sm font-semibold text-white">{section.title}</h2>
          {forYou && (
            <span className="shrink-0 whitespace-nowrap rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-accent">
              For you
            </span>
          )}
        </div>
        {actions}
      </header>
      <div className="flex min-h-0 flex-1 flex-col">{children}</div>
    </section>
  );
}

function Unavailable({ message, onRetry }) {
  return (
    <div className="grid flex-1 place-items-center text-center">
      <div>
        <p className="text-sm text-slate-400">{message || "Temporarily unavailable."}</p>
        {onRetry && (
          <button onClick={onRetry} className="mt-3 rounded-lg border border-line px-3 py-1.5 text-xs text-slate-300 hover:border-line-strong">
            Try again
          </button>
        )}
      </div>
    </div>
  );
}

const Skeleton = ({ rows = 4 }) => (
  <div className="space-y-3" aria-busy="true">
    {Array.from({ length: rows }, (_, i) => (
      <div key={i} className="h-10 animate-pulse rounded-lg bg-white/[0.04]" />
    ))}
  </div>
);

export default function DashboardView({ user, onAsk }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [insight, setInsight] = useState(null);
  const [insightError, setInsightError] = useState(null);
  const [meme, setMeme] = useState(null);
  const [aiMeme, setAiMeme] = useState(null); // today's AI-captioned meme (cached server-side per day)
  const browsedMemes = useRef(false);
  const [votes, setVotes] = useState({});
  const [affinity, setAffinity] = useState(null);
  const [anomalies, setAnomalies] = useState([]);
  const [committeeCoin, setCommitteeCoin] = useState(null);
  const seenMemes = useRef([]);

  const load = useCallback(async (excludeMeme) => {
    setLoading(true);
    setError(null);
    try {
      const d = await getDashboard(excludeMeme);
      setData(d);
      setMeme((cur) => (cur?.ai_generated !== undefined && cur?.id?.startsWith("ai-") ? cur : d.meme));
      if (d.meme) seenMemes.current = [...seenMemes.current, d.meme.id];
      setVotes(Object.fromEntries(d.votes.map((v) => [voteKey(v.section, v.item_id), v.vote])));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  // If the model is slow, the server answers at once with an instant rules-based preview
  // ("pending") and keeps writing the AI one; we pick it up a few seconds later.
  const insightRetry = useRef(null);
  const loadInsight = useCallback(async (attempt = 0) => {
    setInsightError(null);
    clearTimeout(insightRetry.current);
    try {
      const ins = await getInsight();
      setInsight(ins);
      if (ins.pending && attempt < 5) insightRetry.current = setTimeout(() => loadInsight(attempt + 1), 6000);
    } catch (err) {
      setInsightError(err.message);
    }
  }, []);
  useEffect(() => () => clearTimeout(insightRetry.current), []);

  const loadAffinity = useCallback(() => getAffinity().then(setAffinity).catch(() => {}), []);

  useEffect(() => {
    load();
    loadInsight();
    loadAffinity();
    getAnomalies(5).then((r) => setAnomalies(r.anomalies)).catch(() => {});
  }, [load, loadInsight, loadAffinity, user.preferences]);

  /** Optimistic: the thumb lights up at once, and goes back if the save fails. */
  const vote = async (section, itemId, value, item) => {
    const key = voteKey(section, itemId);
    const before = votes[key] || 0;
    setVotes((v) => ({ ...v, [key]: value }));
    try {
      await sendVote(section, itemId, value, value ? item : {});
      loadAffinity(); // the engine learned something: show it
    } catch {
      setVotes((v) => ({ ...v, [key]: before }));
    }
  };

  useEffect(() => {
    let alive = true;
    getDailyMeme()
      .then((m) => {
        if (!alive) return;
        setAiMeme(m);
        if (!browsedMemes.current) setMeme(m); // lead with today's AI meme unless the user already moved on
      })
      .catch(() => {}); // the library meme stays: nothing to show
    return () => {
      alive = false;
    };
  }, []);

  const [remixing, setRemixing] = useState(null); // tone being generated
  const remix = async (tone) => {
    if (!meme || remixing) return;
    const templateId = meme.template_id || `lib:${meme.id}`;
    setRemixing(tone);
    try {
      setMeme(await remixMeme(templateId, tone, meme.top, meme.bottom));
      browsedMemes.current = true;
    } catch {
      /* keep the current meme */
    } finally {
      setRemixing(null);
    }
  };

  const nextMeme = async () => {
    browsedMemes.current = true;
    try {
      const next = await getMeme(meme?.id, seenMemes.current);
      seenMemes.current = [...seenMemes.current, next.id];
      setMeme(next);
    } catch {
      /* keep the current one */
    }
  };

  const prefs = user.preferences;
  const wanted = new Set(prefs.content_types);
  const isForYou = (s) => !s.wants || wanted.has(s.wants);
  // Sections the user asked for come first; all four are always shown
  const ordered = [...SECTIONS].sort((a, b) => Number(!isForYou(a)) - Number(!isForYou(b)));
  const sentiment = data?.sentiment;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  const sectionBody = (s) => {
    if (s.id === "ai_insight") {
      if (insightError) return <Unavailable message={insightError} onRetry={loadInsight} />;
      if (!insight) {
        return (
          <div className="space-y-2" aria-busy="true">
            <p className="text-xs text-slate-500">Writing today's insight for you…</p>
            <Skeleton rows={3} />
          </div>
        );
      }
      return (
        <>
          <blockquote className="flex-1 text-[15px] leading-relaxed text-slate-200">{insight.content}</blockquote>
          <TracePanel trace={insight.trace} />
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
            <p className="text-[11px] text-slate-500">
              {insight.pending && <span className="live-dot mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle" />}
              {insight.model} · new every day · <span className="text-slate-400">Not financial advice</span>
            </p>
            <button
              onClick={() => onAsk(`Today's AI insight said: "${insight.content}" What does this mean for me, and what should I learn next?`)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-accent/40 bg-accent/10 px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent/20"
            >
              Ask the AI Advisor <Icon name="arrow" className="h-3.5 w-3.5" />
            </button>
          </div>
        </>
      );
    }
    if (loading && !data) return <Skeleton />;
    if (s.id === "meme") {
      return (
        <>
          <div className="mb-3 flex flex-wrap items-center justify-center gap-1.5">
            {meme?.id?.startsWith("ai-") && (
              <span className="rounded-full border border-up/40 bg-up/10 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-up">
                {meme.ai_generated ? "✨ AI meme of the day" : "Meme of the day"}
              </span>
            )}
            {meme?.remixed && (
              <span className="rounded-full border border-accent/40 bg-accent/10 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-accent">
                Remix · {meme.tone}{meme.ai_generated ? "" : " (template)"}
              </span>
            )}
            {meme?.match_reason && (
              <p className="rounded-full border border-accent-2/40 bg-accent-2/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-200">
                {meme.match_reason}
              </p>
            )}
          </div>
          <div className="flex flex-1 items-center">
            <MemeCard meme={meme} />
          </div>
          {meme?.source_headline && (
            <p className="mt-2 text-center text-[11px] text-slate-500" dir="auto">
              Inspired by: <span className="text-slate-400">“{meme.source_headline}”</span>
            </p>
          )}
          {(meme?.id?.startsWith("ai-") || meme?.remixed) && <TracePanel trace={meme.trace} className="self-center" />}
          <div className="mt-3 flex flex-wrap items-center justify-center gap-1.5" aria-label="Remix this meme">
            <span className="font-mono text-[10px] uppercase tracking-wider text-slate-500">Remix</span>
            {[["analyst", "🤓 Analyst"], ["degen", "🦍 More degen"], ["sarcastic", "😏 Sarcastic"]].map(([tone, label]) => (
              <button key={tone} onClick={() => remix(tone)} disabled={!!remixing}
                aria-pressed={meme?.tone === tone}
                className={`rounded-full border px-2.5 py-1 text-[11px] transition disabled:opacity-50 ${
                  meme?.tone === tone ? "border-accent/60 bg-accent/15 text-white" : "border-line text-slate-300 hover:border-accent/50 hover:text-white"}`}>
                {remixing === tone ? "Remixing…" : label}
              </button>
            ))}
          </div>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {aiMeme && meme?.id !== aiMeme.id && (
              <button onClick={() => setMeme(aiMeme)} className="inline-flex items-center gap-1.5 rounded-lg border border-up/40 bg-up/10 px-3 py-2 text-xs font-medium text-up hover:bg-up/20">
                ✨ AI meme of the day
              </button>
            )}
            <button onClick={nextMeme} className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong bg-white/[0.04] px-4 py-2 text-xs font-medium text-slate-200 hover:border-accent/50 hover:text-white">
              <Icon name="refresh" className="h-3.5 w-3.5" /> Next Meme
            </button>
          </div>
        </>
      );
    }
    if (s.id === "prices") {
      const p = data?.prices;
      if (!p || p.error) return <Unavailable message={p?.error} onRetry={() => load(meme?.id)} />;
      return (
        <>
          <ul className="flex-1 divide-y divide-line">
            {p.coins.map((c) => (
              <li key={c.id} className="flex items-center gap-3 py-2.5">
                {c.image ? <img src={c.image} alt="" className="h-7 w-7 rounded-full" /> : <span className="h-7 w-7 rounded-full bg-white/10" />}
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-white">{c.name}</p>
                  <p className="text-[11px] text-slate-500">{c.symbol}</p>
                </div>
                {wanted.has("charts") && <Sparkline points={c.sparkline} up={(c.change_7d_pct ?? 0) >= 0} />}
                <div className="num w-28 text-right">
                  <p className="font-mono text-sm text-white">{formatUsd(c.price_usd)}</p>
                  <p className="font-mono text-[11px]">
                    <span className={changeClass(c.change_24h_pct)}>{formatPct(c.change_24h_pct)}</span>
                    <span className="text-slate-600"> 24h</span>
                  </p>
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[11px] text-slate-500">
            {p.source}{wanted.has("charts") ? " · lines show the last 7 days" : ""}
          </p>
        </>
      );
    }
    // news
    const n = data?.news;
    if (!n || n.error) return <Unavailable message={n?.error} onRetry={() => load(meme?.id)} />;
    return (
      <>
        <ul className="flex-1 space-y-1">
          {n.articles.map((a) => (
            <li key={a.id} className="group flex items-start gap-3 rounded-lg px-2 py-2 hover:bg-white/[0.03]">
              <div className="min-w-0 flex-1">
                <a href={a.url} target="_blank" rel="noreferrer" className="line-clamp-2 text-sm text-slate-200 hover:text-accent">
                  {a.title}
                </a>
                <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                  <span>{a.source}</span>
                  {a.published_at && <span>· {timeAgo(a.published_at)}</span>}
                  {a.sentiment && a.sentiment !== "Neutral" && (
                    <span className={`rounded px-1.5 py-px font-medium ${SENTIMENT_STYLE[a.sentiment]}`}>{a.sentiment}</span>
                  )}
                  {a.assets.map((t) => (
                    <span key={t} className="rounded bg-accent/10 px-1.5 py-px font-medium text-accent">{t}</span>
                  ))}
                </p>
              </div>
              <VoteButtons size="sm" label={a.title} value={votes[voteKey("news", a.id)]}
                onVote={(v) => vote("news", a.id, v, { title: a.title, url: a.url, source: a.source, assets: a.assets, coins: a.coins })} />
            </li>
          ))}
        </ul>
        <p className="mt-3 text-[11px] text-slate-500">
          {n.fallback ? "⚠ " : ""}{n.source} · your coins first, then what you voted up
        </p>
      </>
    );
  };

  const sectionVote = (s) => {
    if (s.id === "news") return null; // voted per article
    let itemId, item;
    if (s.id === "prices" && data?.prices?.coins) {
      itemId = `prices-${data.date}`;
      item = { coins: data.prices.coins.map((c) => ({ symbol: c.symbol, change_24h_pct: c.change_24h_pct })) };
    } else if (s.id === "ai_insight" && insight) {
      itemId = insight.id;
      item = { content: insight.content, model: insight.model, day: insight.day };
    } else if (s.id === "meme" && meme) {
      itemId = meme.id;
      item = { template: meme.template, top: meme.top, bottom: meme.bottom, coins: meme.coins,
        investor_types: meme.investor_types, market_mood: meme.market_mood, moods: meme.moods,
        template_id: meme.template_id, ai_generated: !!meme.ai_generated, source_headline: meme.source_headline,
        tone: meme.tone || null };
    } else return null;
    return <VoteButtons label={s.title} value={votes[voteKey(s.id, itemId)]} onVote={(v) => vote(s.id, itemId, v, item)} />;
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-[1400px] px-4 pt-6 pb-16 md:px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm text-slate-400">
              {new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })}
            </p>
            <h1 className="mt-1 text-2xl font-semibold text-white">
              {greeting}{user.name ? `, ${user.name.split(" ")[0]}` : ""} 👋
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Your daily briefing for <span className="text-slate-200">{investorLabel(prefs.investor_type)}</span> ·{" "}
              <span className="text-slate-200">{prefs.interested_assets.join(", ")}</span>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <PersonalizationPanel affinity={affinity} />
            {sentiment && (
              <span
                title="Crypto Fear & Greed Index: the crowd's mood from 0 (extreme fear) to 100 (extreme greed)"
                className={`num inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs ${
                  wanted.has("social") ? "border-accent/40 bg-accent/10 text-white" : "border-line text-slate-300"
                }`}
              >
                <Icon name="chat" className="h-3.5 w-3.5 text-accent" />
                Social sentiment <span className="font-mono font-semibold">{sentiment.value}</span>
                <span className="text-slate-400">{sentiment.classification}</span>
              </span>
            )}
            <button
              onClick={() => load(meme?.id)}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-full border border-line px-3 py-1.5 text-xs text-slate-300 transition hover:border-line-strong hover:text-white disabled:opacity-50"
            >
              <Icon name="refresh" className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
            </button>
          </div>
        </div>

        <AnomalyBanner anomalies={anomalies} onCommittee={setCommitteeCoin}
          onInvestigate={(a) => onAsk(`Our anomaly scanner flagged ${a.name} (${a.symbol}): ${a.message} Investigate: what is driving it according to live data and news, and what risks should I keep in mind?`)} />

        {error ? (
          <div className="card mt-6 p-6">
            <Unavailable message={error} onRetry={() => load()} />
          </div>
        ) : (
          <div className="mt-6 grid gap-4 lg:grid-cols-2">
            {ordered.map((s) => (
              <Card key={s.id} section={s} forYou={s.wants && wanted.has(s.wants)} actions={sectionVote(s)}>
                {sectionBody(s)}
              </Card>
            ))}
          </div>
        )}

        <p className="mt-6 text-center text-[11px] text-slate-500">
          Your 👍 / 👎 train a personal ranking model (Thompson sampling with 15% exploration): news and memes like
          the ones you vote up rise, ones you vote down sink. Change your interests any
          time from your profile. Content types you chose:{" "}
          {prefs.content_types.map((c) => CONTENT_TYPES.find((o) => o.value === c)?.label).join(", ")}.
        </p>
      </div>
      {committeeCoin && <CommitteeModal coin={committeeCoin} onClose={() => setCommitteeCoin(null)} onAsk={onAsk} />}
    </div>
  );
}
