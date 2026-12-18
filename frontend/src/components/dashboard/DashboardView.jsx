import { useCallback, useEffect, useRef, useState } from "react";
import { getAffinity, getAnomalies, getDailyMeme, getDashboard, getInsight, getMeme, remixMeme, sendVote } from "../../api";
import { changeClass, formatPct, formatUsd, timeAgo } from "../../format";
import { locale, ltr, t } from "../../i18n.jsx";
import { CONTENT_TYPES, investorLabel } from "../../profile";
import Icon from "../Icon";
import CommitteeModal from "../CommitteeModal";
import Tag, { SENTIMENT_TONE } from "../Tag";
import TracePanel from "../TracePanel";
import MemeCard from "./MemeCard";
import PersonalizationPanel from "./PersonalizationPanel";
import VoteButtons from "./VoteButtons";

// Each section and the onboarding content type that asks for it (the insight is for everyone)
const SECTIONS = [
  { id: "news", title: "Market News", icon: "news", wants: "news" },
  { id: "prices", title: "Coin Prices", icon: "chart", wants: "charts" },
  { id: "ai_insight", title: "AI Insight of the Day", icon: "spark", wants: null },
  { id: "meme", title: "Meme Studio", icon: "smile", wants: "fun" },
];

const voteKey = (section, id) => `${section}:${id}`;
const REMIX_TONES = [["analyst", "Analyst"], ["degen", "More degen"], ["sarcastic", "Sarcastic"]];
const NEWS_ON_CARD = 4; // the full list lives on the Market & News page

/** One plain sentence about the move; the statistics stay behind "Details". */
function plainSignal(a) {
  const quiet = !a.related_news?.length;
  if (a.kind === "volume_spike") {
    return quiet
      ? t("{name} is being traded far more than usual today, with no clear news behind it", { name: a.name })
      : t("{name} is being traded far more than usual today, and there is related news", { name: a.name });
  }
  const pct = ltr(`${a.value > 0 ? "+" : ""}${Number(a.value).toFixed(1)}%`);
  const vars = { name: a.name, pct };
  if (a.value > 0) return quiet ? t("{name} jumped sharply today ({pct}) with no clear news behind it", vars) : t("{name} jumped sharply today ({pct}), and there is related news", vars);
  return quiet ? t("{name} dropped sharply today ({pct}) with no clear news behind it", vars) : t("{name} dropped sharply today ({pct}), and there is related news", vars);
}

function AnomalyBanner({ anomalies, onInvestigate, onCommittee }) {
  const [i, setI] = useState(0);
  const [details, setDetails] = useState(false);
  if (!anomalies?.length) return null;
  const a = anomalies[i % anomalies.length];
  return (
    <div className="mt-5 rounded-xl border border-amber-400/30 bg-amber-400/[0.06] px-4 py-3" role="status">
      <div className="flex flex-wrap items-center gap-3">
        <span className="live-dot h-2 w-2 shrink-0 rounded-full bg-amber-400" aria-hidden="true" />
        <div className="min-w-0 flex-1 basis-56">
          <p className="text-xs font-medium text-amber-300">
            {t("Unusual move")}
            {anomalies.length > 1 ? ` · ${t("{i} of {n}", { i: (i % anomalies.length) + 1, n: anomalies.length })}` : ""}
          </p>
          <p className="mt-0.5 text-sm text-slate-100">{plainSignal(a)}.</p>
        </div>
        <div className="flex max-w-full flex-wrap items-center gap-2">
          <button onClick={() => setDetails((d) => !d)} aria-expanded={details}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs text-slate-400 hover:text-white">
            <span className="grid h-4 w-4 place-items-center rounded-full border border-current font-serif text-[10px] font-bold italic">i</span>
            {details ? t("Hide details") : t("Details")}
          </button>
          {anomalies.length > 1 && (
            <button onClick={() => { setI((n) => n + 1); setDetails(false); }} className="rounded-lg border border-line px-2.5 py-1.5 text-xs text-slate-300 hover:text-white">
              {t("Next")}
            </button>
          )}
          <button onClick={() => onCommittee(a.symbol)} title={t("Investment committee: an optimist, a skeptic and a risk calculator look at one coin")}
            className="rounded-lg border border-line px-2.5 py-1.5 text-xs text-slate-300 hover:border-line-strong hover:text-white">
            {t("Committee")}
          </button>
          <button onClick={() => onInvestigate(a)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-400/20">
            <Icon name="search" className="h-3.5 w-3.5" /> {t("Investigate with AI")}
          </button>
        </div>
      </div>
      {details && (
        <div className="mt-3 space-y-2 border-t border-amber-400/20 pt-3 text-xs leading-relaxed text-slate-400">
          <p>
            {t("How it was spotted: every 15 minutes we compare each top-50 coin with its own normal day. This move is {z} times bigger than usual (z-score).", { z: ltr(Math.abs(a.z_score)) })}{" "}
            <span className="font-mono text-slate-500" dir="ltr">{a.symbol} · {a.message}</span>
          </p>
          {a.explanation && (
            <p dir="auto" className="border-s-2 border-amber-400/40 ps-2.5 text-slate-300">
              {a.explanation} <span className="font-mono text-[10px] text-slate-500">· {a.explanation_model}</span>
            </p>
          )}
          {a.related_news?.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {a.related_news.slice(0, 3).map((n) => (
                <a key={n.url} href={n.url} target="_blank" rel="noopener noreferrer" title={n.title} dir="auto"
                  className="max-w-[16rem] truncate rounded border border-line px-2 py-0.5 text-[11px] text-slate-400 hover:border-line-strong hover:text-white">
                  {n.source} ↗ {n.title}
                </a>
              ))}
            </div>
          )}
        </div>
      )}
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

/** Every card has the same three parts: a header bar, the content, and a footer line. */
function Card({ section, forYou, actions, children }) {
  return (
    <section className="card flex min-h-[380px] min-w-0 flex-col overflow-hidden transition-colors hover:border-line-strong" aria-labelledby={`dash-${section.id}`}>
      <header className="flex min-h-13 items-center justify-between gap-3 border-b border-line bg-surface-2 px-4 py-2">
        <div className="flex min-w-0 items-center gap-2.5">
          <Icon name={section.icon} className="h-4 w-4 shrink-0 text-slate-400" />
          <h2 id={`dash-${section.id}`} className="truncate text-sm font-semibold text-white">{t(section.title)}</h2>
          {forYou && <Tag tone="accent" className="max-sm:hidden" title={t("You asked for this in your quiz")}>{t("For you")}</Tag>}
        </div>
        {actions}
      </header>
      <div className="flex min-h-0 flex-1 flex-col p-4">{children}</div>
    </section>
  );
}

const Foot = ({ children }) => (
  <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3 text-[11px] text-slate-500">{children}</div>
);

function Unavailable({ message, onRetry }) {
  return (
    <div className="grid flex-1 place-items-center text-center">
      <div>
        <p className="text-sm text-slate-400">{message ? t(message) : t("Temporarily unavailable.")}</p>
        {onRetry && (
          <button onClick={onRetry} className="mt-3 rounded-lg border border-line px-3 py-1.5 text-xs text-slate-300 hover:border-line-strong">
            {t("Try again")}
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

export default function DashboardView({ user, onAsk, onOpenMarket }) {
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
  const greeting = t(hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening");

  const sectionBody = (s) => {
    if (s.id === "ai_insight") {
      if (insightError) return <Unavailable message={insightError} onRetry={loadInsight} />;
      if (!insight) {
        return (
          <div className="space-y-2" aria-busy="true">
            <p className="text-xs text-slate-500">{t("Writing today's insight for you…")}</p>
            <Skeleton rows={3} />
          </div>
        );
      }
      return (
        <>
          <blockquote dir="auto" className="flex-1 text-base leading-relaxed text-pretty text-slate-100">{insight.content}</blockquote>
          <TracePanel trace={insight.trace} />
          <Foot>
            <p>
              {insight.pending && <span className="live-dot me-1.5 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle" />}
              {insight.model} · {t("new every day")} · <span className="text-slate-400">{t("Not financial advice")}</span>
            </p>
            <button
              onClick={() => onAsk(t("Today's AI insight said: \"{text}\" What does this mean for me, and what should I learn next?", { text: insight.content }))}
              className="inline-flex items-center gap-1.5 rounded-lg border border-accent/40 bg-accent/10 px-3 py-1.5 text-xs font-medium text-accent hover:bg-accent/20"
            >
              {t("Ask the AI Advisor")} <Icon name="arrow" className="h-3.5 w-3.5 rtl:rotate-180" />
            </button>
          </Foot>
        </>
      );
    }
    if (loading && !data) return <Skeleton />;
    if (s.id === "meme") {
      const daily = meme?.id?.startsWith("ai-");
      return (
        <>
          <MemeCard meme={meme} dimmed={!!remixing} />
          <div className="mt-3 flex min-h-5 flex-wrap items-center gap-1.5">
            {daily && <Tag tone="up" dot>{meme.ai_generated ? t("AI meme of the day") : t("Meme of the day")}</Tag>}
            {meme?.remixed && <Tag tone="accent" dot>{t("Remix:")} {t(REMIX_TONES.find(([k]) => k === meme.tone)?.[1] || meme.tone)}{meme.ai_generated ? "" : ` ${t("(template)")}`}</Tag>}
            {meme?.match_reason && <span className="min-w-0 truncate text-xs text-slate-400" title={meme.match_reason}>{meme.match_reason}</span>}
          </div>
          {meme?.source_headline && (
            <p className="mt-1.5 line-clamp-2 text-xs text-slate-500" dir="auto">
              {t("Inspired by:")} <span className="text-slate-400">“{meme.source_headline}”</span>
            </p>
          )}
          {(daily || meme?.remixed) && <TracePanel trace={meme.trace} />}
          <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-4">
            <div className="flex rounded-lg border border-line bg-surface-2 p-0.5" role="group" aria-label={t("Remix the caption")}>
              {REMIX_TONES.map(([tone, label]) => (
                <button key={tone} onClick={() => remix(tone)} disabled={!!remixing || !meme} aria-pressed={meme?.tone === tone}
                  className={`whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors disabled:cursor-wait ${
                    remixing === tone ? "live-dot bg-accent/15 text-accent" : meme?.tone === tone ? "bg-white/10 text-white" : "text-slate-400 enabled:hover:text-white"}`}>
                  {t(label)}
                </button>
              ))}
            </div>
            <div className="flex gap-2">
              {aiMeme && meme?.id !== aiMeme.id && (
                <button onClick={() => setMeme(aiMeme)} className="rounded-lg px-2.5 py-2 text-xs font-medium text-slate-300 transition-colors hover:text-white">
                  {t("Today's meme")}
                </button>
              )}
              <button onClick={nextMeme} className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong px-3 py-2 text-xs font-medium text-slate-200 transition-colors hover:border-accent/50 hover:text-white">
                <Icon name="refresh" className="h-3.5 w-3.5" /> {t("Next meme")}
              </button>
            </div>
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
                  <p className="font-mono text-[11px] text-slate-500">{c.symbol}</p>
                </div>
                {wanted.has("charts") && <Sparkline points={c.sparkline} up={(c.change_7d_pct ?? 0) >= 0} />}
                <div className="num w-28 text-end">
                  <p className="font-mono text-sm text-white">{formatUsd(c.price_usd)}</p>
                  <p className="font-mono text-[11px]">
                    <span className={changeClass(c.change_24h_pct)}>{formatPct(c.change_24h_pct)}</span>
                    <span className="text-slate-600"> {t("24h")}</span>
                  </p>
                </div>
              </li>
            ))}
          </ul>
          <Foot>{p.source}{wanted.has("charts") ? ` · ${t("lines show the last 7 days")}` : ""}</Foot>
        </>
      );
    }
    // news
    const n = data?.news;
    if (!n || n.error) return <Unavailable message={n?.error} onRetry={() => load(meme?.id)} />;
    return (
      <>
        <ul className="-my-1 flex-1 divide-y divide-line">
          {n.articles.slice(0, NEWS_ON_CARD).map((a) => (
            <li key={a.id} className="flex items-start gap-3 py-4">
              <div className="min-w-0 flex-1">
                <a href={a.url} target="_blank" rel="noreferrer" dir="auto" className="line-clamp-2 text-sm leading-snug text-slate-100 transition-colors hover:text-accent">
                  {a.title}
                </a>
                <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                  <span>{a.source}</span>
                  {a.published_at && <span>· {timeAgo(a.published_at)}</span>}
                  {a.sentiment && a.sentiment !== "Neutral" && (
                    <Tag tone={SENTIMENT_TONE[a.sentiment]} dot>{t(a.sentiment)}</Tag>
                  )}
                  {a.assets.map((tk) => (
                    <Tag key={tk}>{tk}</Tag>
                  ))}
                </p>
              </div>
              <VoteButtons size="sm" label={a.title} value={votes[voteKey("news", a.id)]}
                onVote={(v) => vote("news", a.id, v, { title: a.title, url: a.url, source: a.source, assets: a.assets, coins: a.coins })} />
            </li>
          ))}
        </ul>
        <Foot>
          <span>{n.fallback ? `${t("Saved list: feeds are down")} · ` : ""}{t("Your coins first, then what you voted up")}</span>
          {onOpenMarket && (
            <button onClick={onOpenMarket} className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-accent/50 hover:text-white">
              {t("View all news")} <Icon name="arrow" className="h-3.5 w-3.5 rtl:rotate-180" />
            </button>
          )}
        </Foot>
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
    return <VoteButtons label={t(s.title)} value={votes[voteKey(s.id, itemId)]} onVote={(v) => vote(s.id, itemId, v, item)} />;
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-[1280px] px-4 pt-6 pb-16 md:px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm text-slate-400">
              {new Date().toLocaleDateString(locale(), { weekday: "long", month: "long", day: "numeric" })}
            </p>
            <h1 className="mt-1 text-2xl font-semibold text-white">
              {greeting}{user.name ? `, ${user.name.split(" ")[0]}` : ""}
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              {t("Your daily briefing for")} <span className="text-slate-200">{t(investorLabel(prefs.investor_type))}</span> ·{" "}
              <span className="text-slate-200">{prefs.interested_assets.join(", ")}</span>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <PersonalizationPanel affinity={affinity} />
            {sentiment && (
              <span
                title={t("Crypto Fear & Greed Index: the crowd's mood from 0 (extreme fear) to 100 (extreme greed)")}
                className={`num inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs ${
                  wanted.has("social") ? "border-accent/40 bg-accent/10 text-white" : "border-line text-slate-300"
                }`}
              >
                <Icon name="chat" className="h-3.5 w-3.5 text-accent" />
                {t("Social sentiment")} <span className="font-mono font-semibold">{sentiment.value}</span>
                <span className="text-slate-400">{t(sentiment.classification)}</span>
              </span>
            )}
            <button
              onClick={() => load(meme?.id)}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-full border border-line px-3 py-1.5 text-xs text-slate-300 transition hover:border-line-strong hover:text-white disabled:opacity-50"
            >
              <Icon name="refresh" className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> {t("Refresh")}
            </button>
          </div>
        </div>

        <AnomalyBanner anomalies={anomalies} onCommittee={setCommitteeCoin}
          onInvestigate={(a) => onAsk(t("Our anomaly scanner flagged {name} ({symbol}): {msg} Investigate: what is driving it according to live data and news, and what risks should I keep in mind?", { name: a.name, symbol: a.symbol, msg: a.message }))} />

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
          {t("Your 👍 / 👎 teach the dashboard what you like: news and memes like the ones you vote up rise, ones you vote down sink. Change your interests any time from your profile. Content you chose:")}{" "}
          {prefs.content_types.map((c) => t(CONTENT_TYPES.find((o) => o.value === c)?.label || c)).join(", ")}.
        </p>
      </div>
      {committeeCoin && <CommitteeModal coin={committeeCoin} onClose={() => setCommitteeCoin(null)} onAsk={onAsk} />}
    </div>
  );
}
