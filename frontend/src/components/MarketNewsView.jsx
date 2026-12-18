import { t } from "../i18n.jsx";
import { useEffect, useState } from "react";
import { getMarket, getNews } from "../api";
import CommitteeModal from "./CommitteeModal";
import { changeClass, formatCompactUsd, formatPct, formatUsd, timeAgo } from "../format";
import MarketHeatmap from "./charts/MarketHeatmap";
import PriceChart from "./charts/PriceChart";
import Icon from "./Icon";
import Tag, { SENTIMENT_TONE } from "./Tag";

const NEWS_FILTERS = ["ALL", "BTC", "ETH", "SOL", "DEFI", "REGULATION"];
const SHOWN = 8;

// Known stablecoins and tokenized off-chain assets (gold, loans), plus a safety net:
// a "USD" ticker priced at ~$1 that barely moves.
const STABLE_IDS = new Set(["tether", "usd-coin", "dai", "ethena-usde", "first-digital-usd", "usds", "paypal-usd",
  "true-usd", "usd1-wrapped-by-world-liberty-financial", "frax", "binance-usd",
  "tether-gold", "pax-gold", "figure-heloc"]);
const isStable = (c) =>
  STABLE_IDS.has(c.id) ||
  (/USD/i.test(c.symbol) && Math.abs((c.price_usd ?? 0) - 1) < 0.03 && Math.abs(c.change_24h_pct ?? 0) < 1);

const FG_BANDS = [
  { max: 25, label: "Extreme Fear", color: "#EF4444", text: "Investors are very worried. Historically a time of heavy selling and high uncertainty." },
  { max: 45, label: "Fear", color: "#F97316", text: "Sentiment is cautious. Prices often feel shaky and news is read negatively." },
  { max: 55, label: "Neutral", color: "#94A3B8", text: "No strong emotion in the market either way." },
  { max: 75, label: "Greed", color: "#84CC16", text: "Optimism is building. Buyers are more willing to pay up." },
  { max: 100, label: "Extreme Greed", color: "#10B981", text: "Euphoria. Markets can be overheated and more prone to sharp pullbacks." },
];
const bandOf = (v) => FG_BANDS.find((b) => v <= b.max);

function AskButton({ onClick, label = t("Ask AI") }) {
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 text-[11px] font-medium text-accent transition hover:bg-accent/20"
    >
      <Icon name="spark" className="h-3 w-3" /> {label}
    </button>
  );
}

/** Semicircle gauge, 0 (left) to 100 (right). */
function FearGreedGauge({ fg, onAsk }) {
  if (!fg) return <div className="card grid min-h-[220px] place-items-center p-5 text-sm text-slate-500">{t("Fear & Greed unavailable")}</div>;
  const band = bandOf(fg.value);
  const angle = Math.PI * (1 - fg.value / 100); // radians, from the left
  const nx = 100 + 72 * Math.cos(angle);
  const ny = 100 - 72 * Math.sin(angle);
  return (
    <div className="card flex flex-col p-5">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-sm font-semibold text-white">{t("Fear & Greed Index")}</h2>
          <p className="text-[11px] text-slate-500">{t("Market mood, 0 to 100")} · alternative.me</p>
        </div>
        <AskButton onClick={() => onAsk(t("The Fear & Greed Index is {value} ({mood}). What does that mean for me, and how should I react?", { value: fg.value, mood: t(fg.classification) }))} />
      </div>
      <svg viewBox="0 0 200 115" className="mx-auto mt-3 w-full max-w-[260px]" aria-label={`${t("Fear & Greed Index")} ${fg.value}`}>
        <defs>
          <linearGradient id="fg" x1="0" x2="1">
            <stop offset="0%" stopColor="#EF4444" />
            <stop offset="35%" stopColor="#F97316" />
            <stop offset="50%" stopColor="#94A3B8" />
            <stop offset="70%" stopColor="#84CC16" />
            <stop offset="100%" stopColor="#10B981" />
          </linearGradient>
        </defs>
        <path d="M 16 100 A 84 84 0 0 1 184 100" fill="none" stroke="url(#fg)" strokeWidth="12" strokeLinecap="round" />
        <line x1="100" y1="100" x2={nx} y2={ny} stroke="white" strokeWidth="3" strokeLinecap="round" />
        <circle cx="100" cy="100" r="6" fill="white" />
      </svg>
      <div className="-mt-1 text-center">
        <div className="num text-4xl font-semibold text-white">{fg.value}</div>
        <div className="text-sm font-medium" style={{ color: band.color }}>{t(fg.classification)}</div>
      </div>
      <p className="mt-3 text-xs leading-relaxed text-slate-400">{t(band.text)} {t("It measures emotion, not value, and it does not predict prices.")}</p>
    </div>
  );
}

const NEWS_SOURCES = ["ALL", "CoinDesk", "Cointelegraph", "Decrypt", "Bitcoin Magazine", "CryptoCompare"];
const SENTIMENTS = [
  { id: "ALL", label: "Any mood", on: "bg-white/10 text-white" },
  { id: "Bullish", label: "Bullish", on: "bg-up/15 text-up" },
  { id: "Bearish", label: "Bearish", on: "bg-down/15 text-red-300" },
  { id: "Neutral", label: "Neutral", on: "bg-white/10 text-slate-200" },
];
function Pill({ active, onClick, children, activeClass = "bg-white/10 text-white" }) {
  return (
    <button onClick={onClick} aria-pressed={active}
      className={`whitespace-nowrap rounded-full px-3 py-1 text-[11px] font-medium transition ${active ? activeClass : "text-slate-500 hover:text-slate-300"}`}>
      {children}
    </button>
  );
}

function CoinTile({ coin, onAsk, onChart, onCommittee, selected }) {
  return (
    <div className={`card flex flex-col gap-3 p-4 transition hover:border-line-strong ${selected ? "border-accent/50" : ""}`}>
      <div className="flex items-center gap-2.5">
        {coin.image ? (
          <img src={coin.image} alt="" className="h-8 w-8 rounded-full" />
        ) : (
          <span className="grid h-8 w-8 place-items-center rounded-full bg-white/5 text-[10px] font-bold">{coin.symbol}</span>
        )}
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-white">{coin.symbol}</div>
          <div className="truncate text-[11px] text-slate-500">{coin.name}</div>
        </div>
        {coin.market_cap_rank && <span className="num text-[11px] text-slate-600">#{coin.market_cap_rank}</span>}
      </div>
      <div className="num">
        <div className="font-mono text-lg font-semibold text-white">{formatUsd(coin.price_usd)}</div>
        <div className="flex items-center justify-between text-[11px]">
          <span className={`font-mono ${changeClass(coin.change_24h_pct)}`}>{formatPct(coin.change_24h_pct)} {t("24h")}</span>
          <span className="text-slate-500">{t("MCap")} {formatCompactUsd(coin.market_cap_usd)}</span>
        </div>
      </div>
      <div className="flex items-center justify-between">
        <AskButton onClick={() => onAsk(t("Give me a quick analysis of {name} ({symbol}): price action, what's driving it, and the key risks.", { name: coin.name, symbol: coin.symbol }))} />
        <span className="flex items-center gap-2.5">
          <button onClick={() => onCommittee(coin.symbol)} title={t("Investment committee: an optimist, a skeptic and a risk calculator look at one coin")}
            className="text-[11px] font-medium text-indigo-300 hover:text-white">
            ⚖ {t("Committee")}
          </button>
          <button onClick={() => onChart(coin.id)} className="text-[11px] text-slate-500 hover:text-white">
            {t("Chart")} ↗
          </button>
        </span>
      </div>
    </div>
  );
}

function NewsCard({ a, onAsk }) {
  return (
    <article className="card flex flex-col p-4 transition hover:border-line-strong">
      <div className="flex items-center gap-2 text-[11px] text-slate-500">
        <span className="font-medium text-slate-300">{a.source}</span>
        <span>·</span>
        <span>{timeAgo(a.published_at)}</span>
        {a.sentiment && (
          <Tag tone={SENTIMENT_TONE[a.sentiment]} dot className="ms-auto">{t(a.sentiment)}</Tag>
        )}
      </div>
      <a href={a.url} target="_blank" rel="noreferrer" dir="auto" className="mt-2 text-sm leading-snug font-semibold text-white hover:text-accent">
        {a.title}
      </a>
      <p dir="auto" className="mt-1.5 line-clamp-3 flex-1 text-xs leading-relaxed text-slate-400">{a.summary}</p>
      <div className="mt-3 flex items-center justify-between">
        <AskButton onClick={() => onAsk(t("Explain this news and what it could mean for the market: \"{title}\" ({source}).", { title: a.title, source: a.source }))} />
        <a href={a.url} target="_blank" rel="noreferrer" className="text-[11px] text-slate-500 hover:text-slate-300">{t("Read")} ↗</a>
      </div>
    </article>
  );
}

function Skeleton({ className }) {
  return <div className={`card animate-pulse bg-white/[0.02] ${className}`} />;
}

export default function MarketNewsView({ fearGreed, onAsk }) {
  const [source, setSource] = useState("ALL");
  const [sentiment, setSentiment] = useState("ALL");
  const [committeeCoin, setCommitteeCoin] = useState(null);
  const [coins, setCoins] = useState(null);
  const [news, setNews] = useState(null);
  const [filter, setFilter] = useState("ALL");
  const [hideStable, setHideStable] = useState(() => localStorage.getItem("cryptoadvisor.hideStable") !== "0");
  const [errors, setErrors] = useState({});
  const [selectedId, setSelectedId] = useState("bitcoin");

  useEffect(() => {
    let alive = true;
    const load = () =>
      getMarket(25)
        .then((c) => alive && (setCoins(c), setErrors((e) => ({ ...e, market: null }))))
        .catch((err) => alive && setErrors((e) => ({ ...e, market: err.message })));
    load();
    const id = setInterval(load, 60_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    let alive = true;
    setNews(null);
    getNews(filter, 12, { source, sentiment })
      .then((n) => alive && (setNews(n), setErrors((e) => ({ ...e, news: null }))))
      .catch((err) => alive && (setNews([]), setErrors((e) => ({ ...e, news: err.message }))));
    return () => {
      alive = false;
    };
  }, [filter, source, sentiment]);

  const toggleStable = () => {
    localStorage.setItem("cryptoadvisor.hideStable", hideStable ? "0" : "1");
    setHideStable(!hideStable);
  };
  const visible = coins && (hideStable ? coins.filter((c) => !isStable(c)) : coins);
  const shown = visible?.slice(0, SHOWN);
  const selected = coins?.find((c) => c.id === selectedId) ?? coins?.[0];
  const showChart = (id) => {
    setSelectedId(id);
    document.getElementById("market-map")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-10 px-4 py-8 sm:px-6">
        <section>
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h1 className="text-xl font-semibold text-white">{t("Market overview")}</h1>
              <p className="text-xs text-slate-500">{t("Top coins by market cap · live from CoinGecko · refreshes every minute")}</p>
            </div>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-400 select-none">
              <button
                type="button"
                role="switch"
                aria-checked={hideStable}
                onClick={toggleStable}
                className={`relative h-5 w-9 rounded-full transition ${hideStable ? "bg-accent" : "bg-white/10"}`}
              >
                <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all ${hideStable ? "left-[18px]" : "left-0.5"}`} />
              </button>
              {t("Hide stablecoins")}
            </label>
          </div>
          <div id="market-map" className="mb-4 grid scroll-mt-4 gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            <div className="card p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-white">{t("Market heatmap")}</h2>
                  <p className="text-[11px] text-slate-500">{t("Tile size = market cap · color = 24h change · click a tile to chart it")}</p>
                </div>
                <div dir="ltr" className="flex items-center gap-1.5 text-[10px] text-slate-500">
                  <span>-6%</span>
                  <span className="h-2 w-24 rounded-full" style={{ background: "linear-gradient(90deg, rgb(220 38 38), rgb(30 41 59), rgb(16 185 129))" }} />
                  <span>+6%</span>
                </div>
              </div>
              {visible ? (
                <MarketHeatmap coins={visible.slice(0, 20)} selectedId={selected?.id} onSelect={setSelectedId} />
              ) : (
                <div className="h-[320px] animate-pulse rounded-lg bg-white/[0.03] sm:h-[380px]" />
              )}
            </div>
            {selected ? <PriceChart coin={selected} onAsk={onAsk} /> : <Skeleton className="min-h-[380px]" />}
          </div>
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
              {errors.market && !coins && <p className="col-span-full text-sm text-red-300">{errors.market}</p>}
              {shown
                ? shown.map((c) => <CoinTile key={c.id} coin={c} onAsk={onAsk} onChart={showChart} onCommittee={setCommitteeCoin} selected={c.id === selected?.id} />)
                : !errors.market && Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-[150px]" />)}
            </div>
            <FearGreedGauge fg={fearGreed} onAsk={onAsk} />
          </div>
        </section>

        <section>
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-xl font-semibold text-white">{t("Latest crypto news")}</h2>
              <p className="text-xs text-slate-500">{t("5 sources merged and deduplicated · sentiment is a keyword score, a hint not a signal")}</p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {NEWS_FILTERS.map((f) => (
                <button
                  key={f}
                  onClick={() => setFilter(f)}
                  className={`rounded-full px-3 py-1 text-[11px] font-medium transition ${
                    filter === f ? "bg-white/10 text-white" : "text-slate-500 hover:text-slate-300"
                  }`}
                >
                  {f === "ALL" ? t("All") : f === "DEFI" ? "DeFi" : f === "REGULATION" ? t("Regulation") : f}
                </button>
              ))}
            </div>
          </div>
          <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2">
            <div className="flex flex-wrap items-center gap-1" role="group" aria-label={t("News source")}>
              <span className="me-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-600">{t("Source")}</span>
              {NEWS_SOURCES.map((s) => (
                <Pill key={s} active={source === s} onClick={() => setSource(s)}>{s === "ALL" ? t("All") : s}</Pill>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-1" role="group" aria-label={t("Sentiment")}>
              <span className="me-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-600">{t("Sentiment")}</span>
              {SENTIMENTS.map((s) => (
                <Pill key={s.id} active={sentiment === s.id} activeClass={s.on} onClick={() => setSentiment(s.id)}>{t(s.label)}</Pill>
              ))}
            </div>
          </div>
          {errors.news && <p className="mb-3 text-sm text-red-300">{errors.news}</p>}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {news
              ? news.map((a) => <NewsCard key={a.url} a={a} onAsk={onAsk} />)
              : Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-[170px]" />)}
            {news && news.length === 0 && !errors.news && (
              <p className="col-span-full text-sm text-slate-500">{t("No recent articles match these filters.")}</p>
            )}
          </div>
        </section>
      </div>
      {committeeCoin && <CommitteeModal coin={committeeCoin} onClose={() => setCommitteeCoin(null)} onAsk={onAsk} />}
    </div>
  );
}
