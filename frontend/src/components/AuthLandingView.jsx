import { AnimatePresence, LazyMotion, MotionConfig, domMax, m } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { getMarket, getTicker, login, register } from "../api";
import { changeClass, formatPct, formatUsd } from "../format";
import Icon from "./Icon";
import Logo from "./Logo";

const DEMO = { email: "demo@cryptoadvisor.ai", password: "Demo1234!" };
const STRIP = ["BTC", "ETH", "SOL", "BNB", "XRP"];
// The real "medium" tier of calculate_portfolio_allocation (backend/tools.py RISK_TIERS)
const SAMPLE_ALLOCATION = [
  { symbol: "BTC", pct: 45, color: "#f7931a" },
  { symbol: "ETH", pct: 30, color: "#6366f1" },
  { symbol: "SOL", pct: 15, color: "#14f195" },
  { symbol: "USDC", pct: 10, color: "#2775ca" },
];
const EASE = [0.22, 1, 0.36, 1];
const rise = (delay = 0) => ({
  initial: { opacity: 0, y: 16 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.6, delay, ease: EASE },
});

/** Live prices for the strip + Fear & Greed. Both endpoints are public and cached on the server. */
function useLandingMarket() {
  const [data, setData] = useState({ coins: null, fearGreed: null });
  useEffect(() => {
    let alive = true;
    getMarket(12)
      .then((coins) => alive && setData((d) => ({ ...d, coins: STRIP.map((s) => coins.find((c) => c.symbol === s)).filter(Boolean) })))
      .catch(() => {});
    getTicker()
      .then((t) => alive && setData((d) => ({ ...d, fearGreed: t.fear_greed, coins: d.coins ?? t.coins })))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);
  return data;
}

// --- background: dot grid + mouse spotlight + market-mood glow ---------------------------
function Atmosphere({ btcUp, fear }) {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      <div className="landing-grid absolute inset-0" />
      <div className="landing-spotlight absolute inset-0" />
      <div
        className="absolute -left-40 -top-40 h-[34rem] w-[34rem] rounded-full blur-3xl transition-colors duration-1000"
        style={{ background: btcUp === false ? "rgb(239 68 68 / 0.10)" : btcUp ? "rgb(16 185 129 / 0.12)" : "rgb(34 211 238 / 0.08)" }}
      />
      <div
        className="absolute -right-32 top-1/3 h-[30rem] w-[30rem] rounded-full blur-3xl transition-colors duration-1000"
        style={{ background: fear ? "rgb(245 158 11 / 0.09)" : "rgb(99 102 241 / 0.10)" }}
      />
    </div>
  );
}

// --- live ticker strip --------------------------------------------------------------------
function TickerStrip({ coins, fearGreed }) {
  const items = coins?.length ? coins : null;
  const row = (key) => (
    <div key={key} className="flex shrink-0 items-center gap-7 pr-7" aria-hidden={key === "b"}>
      {items.map((c) => (
        <span key={c.symbol} className="num flex items-center gap-2 text-xs">
          <span className="font-semibold text-slate-300">{c.symbol}</span>
          <span className="font-mono text-white">{formatUsd(c.price_usd)}</span>
          <span className={`font-mono ${changeClass(c.change_24h_pct)}`}>{formatPct(c.change_24h_pct)}</span>
        </span>
      ))}
      {fearGreed && (
        <span className="num flex items-center gap-2 text-xs">
          <span className="text-slate-500">Fear &amp; Greed</span>
          <span className="font-mono font-semibold text-white">{fearGreed.value}</span>
          <span className="text-slate-400">{fearGreed.classification}</span>
        </span>
      )}
    </div>
  );
  return (
    <div className="marquee relative flex h-10 items-center overflow-hidden rounded-xl border border-line bg-white/[0.02]">
      <span className="z-10 flex h-full shrink-0 items-center gap-1.5 border-r border-line bg-obsidian/80 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400 backdrop-blur">
        <span className="live-dot h-1.5 w-1.5 rounded-full bg-up" /> Live
      </span>
      <div className="marquee-mask min-w-0 flex-1 overflow-hidden">
        {items ? (
          <div className="marquee-track flex w-max">{[row("a"), row("b")]}</div>
        ) : (
          <div className="flex gap-6 px-4">
            {STRIP.map((s) => <span key={s} className="h-3 w-24 animate-pulse rounded bg-white/5" />)}
          </div>
        )}
      </div>
    </div>
  );
}

// --- bento preview cards ---------------------------------------------------------------
function Bento({ children, className = "", delay }) {
  return (
    <m.div
      {...rise(delay)}
      whileHover={{ y: -3 }}
      className={`group relative rounded-2xl border border-white/[0.07] bg-white/[0.025] p-4 backdrop-blur-sm transition-colors hover:border-white/[0.14] ${className}`}
    >
      {children}
    </m.div>
  );
}

function CardLabel({ icon, children, right }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
        <Icon name={icon} className="h-3.5 w-3.5 text-accent" /> {children}
      </span>
      {right}
    </div>
  );
}

function SentimentCard({ fearGreed, delay }) {
  const value = fearGreed?.value ?? 0;
  const tone = value <= 25 ? "#ef4444" : value <= 45 ? "#f59e0b" : value <= 55 ? "#94a3b8" : "#10b981";
  // Half circle from left (0) to right (100); the dot sits at the value
  const angle = Math.PI * (1 - value / 100);
  const dot = { x: 60 + 46 * Math.cos(angle), y: 58 - 46 * Math.sin(angle) };
  return (
    <Bento delay={delay} className="min-h-[156px]">
      <CardLabel icon="activity" right={
        <span className="relative flex h-2 w-2">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full opacity-60" style={{ background: tone }} />
          <span className="relative inline-flex h-2 w-2 rounded-full" style={{ background: tone }} />
        </span>
      }>Sentiment pulse</CardLabel>
      <div className="mt-2 flex items-end gap-3">
        <svg viewBox="0 0 120 66" className="h-[66px] w-[120px] shrink-0" role="img"
          aria-label={fearGreed ? `Fear and Greed ${value}, ${fearGreed.classification}` : "Loading sentiment"}>
          <defs>
            <linearGradient id="fg-arc" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor="#ef4444" /><stop offset="50%" stopColor="#f59e0b" /><stop offset="100%" stopColor="#10b981" />
            </linearGradient>
          </defs>
          <path d="M14 58 A46 46 0 0 1 106 58" fill="none" stroke="rgb(255 255 255 / 0.07)" strokeWidth="8" strokeLinecap="round" />
          {fearGreed && (
            <>
              <m.path d="M14 58 A46 46 0 0 1 106 58" fill="none" stroke="url(#fg-arc)" strokeWidth="8" strokeLinecap="round"
                initial={{ pathLength: 0 }} animate={{ pathLength: Math.max(value / 100, 0.02) }}
                transition={{ duration: 1.2, delay: delay + 0.2, ease: EASE }} />
              <m.circle r="5" fill="#0b1120" stroke={tone} strokeWidth="2.5" cx={dot.x} cy={dot.y}
                initial={{ opacity: 0, scale: 0 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: delay + 1.1 }} />
            </>
          )}
        </svg>
        <div className="num pb-1">
          <div className="font-mono text-3xl font-semibold leading-none text-white">{fearGreed ? value : "–"}</div>
          <div className="mt-1 text-xs font-medium" style={{ color: fearGreed ? tone : undefined }}>
            {fearGreed?.classification ?? "Loading…"}
          </div>
        </div>
      </div>
      <p className="mt-2 text-[11px] text-slate-500">Real Fear &amp; Greed Index, refreshed daily.</p>
    </Bento>
  );
}

function AllocationCard({ delay }) {
  const [hover, setHover] = useState(null);
  return (
    <Bento delay={delay} className="min-h-[156px]">
      <CardLabel icon="pie" right={<span className="rounded-full border border-up/30 bg-up/10 px-2 py-0.5 text-[10px] font-medium text-up">Zero LLM math</span>}>
        Deterministic allocation
      </CardLabel>
      <div className="mt-4 flex h-3 overflow-hidden rounded-full bg-white/5" onMouseLeave={() => setHover(null)}>
        {SAMPLE_ALLOCATION.map((a, i) => (
          <m.div key={a.symbol} title={`${a.symbol} ${a.pct}%`} onMouseEnter={() => setHover(a.symbol)}
            className="h-full first:rounded-l-full last:rounded-r-full" style={{ background: a.color, opacity: hover && hover !== a.symbol ? 0.35 : 1 }}
            initial={{ width: 0 }} animate={{ width: `${a.pct}%` }} transition={{ duration: 0.9, delay: delay + 0.15 + i * 0.12, ease: EASE }} />
        ))}
      </div>
      <div className="num mt-3 grid grid-cols-4 gap-1 text-[11px]">
        {SAMPLE_ALLOCATION.map((a) => (
          <span key={a.symbol} className={`flex items-center gap-1 transition-opacity ${hover && hover !== a.symbol ? "opacity-40" : ""}`}>
            <span className="h-1.5 w-1.5 rounded-full" style={{ background: a.color }} />
            <span className="text-slate-300">{a.symbol}</span>
            <span className="font-mono text-slate-500">{a.pct}%</span>
          </span>
        ))}
      </div>
      <p className="mt-3 text-[11px] text-slate-500">
        <span className="text-slate-300 group-hover:text-accent">Computed by code, to the cent.</span> The AI explains it, never calculates it.
      </p>
    </Bento>
  );
}

function useTypewriter(text, delayMs) {
  const [shown, setShown] = useState("");
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  useEffect(() => {
    if (!text) return undefined;
    if (reduce) {
      setShown(text);
      return undefined;
    }
    setShown("");
    let i = 0;
    let timer;
    const start = setTimeout(() => {
      timer = setInterval(() => {
        i += 2;
        setShown(text.slice(0, i));
        if (i >= text.length) clearInterval(timer);
      }, 22);
    }, delayMs);
    return () => (clearTimeout(start), clearInterval(timer));
  }, [text, delayMs, reduce]);
  return shown;
}

function AgentCard({ coins, fearGreed, delay }) {
  const btc = coins?.find((c) => c.symbol === "BTC");
  const answer = btc
    ? `BTC is ${formatUsd(btc.price_usd)} (${formatPct(btc.change_24h_pct)} in 24h, CoinGecko). ` +
      (fearGreed ? `Sentiment still reads ${fearGreed.value}/100, ${fearGreed.classification}, ` : "") +
      "so size any position for volatility, not for the bounce."
    : "";
  const typed = useTypewriter(answer, (delay + 0.5) * 1000);
  const done = answer && typed.length >= answer.length;
  return (
    <Bento delay={delay} className="min-h-[178px] sm:col-span-2">
      <CardLabel icon="spark" right={
        <span className="flex items-center gap-1.5 text-[10px] text-slate-500">
          <span className={`h-1.5 w-1.5 rounded-full ${done ? "bg-up" : "live-dot bg-accent"}`} /> {done ? "Grounded answer" : "Calling tools…"}
        </span>
      }>AI agent, live</CardLabel>
      <div className="mt-3 flex justify-end">
        <span className="rounded-2xl rounded-br-md bg-white/[0.06] px-3 py-1.5 text-xs text-slate-200">Why is Bitcoin moving today?</span>
      </div>
      <div className="mt-2 flex gap-2">
        <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-accent to-accent-2 text-obsidian">
          <Icon name="spark" className="h-3.5 w-3.5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="num min-h-[2.5rem] text-xs leading-relaxed text-slate-300">
            {typed || <span className="text-slate-600">get_coin_price_and_metrics · get_fear_greed_index…</span>}
            {answer && !done && <span className="ml-0.5 inline-block h-3 w-[2px] translate-y-0.5 animate-pulse bg-accent" />}
          </p>
          <div className={`mt-2 flex flex-wrap gap-1.5 transition-opacity duration-500 ${done ? "opacity-100" : "opacity-0"}`}>
            {["CoinGecko verified", "NFA enforced"].map((b) => (
              <span key={b} className="rounded-full border border-up/25 bg-up/10 px-2 py-0.5 text-[10px] font-medium text-up">✓ {b}</span>
            ))}
          </div>
        </div>
      </div>
    </Bento>
  );
}

// --- auth card --------------------------------------------------------------------------
function Field({ label, ...props }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-slate-400">{label}</span>
      <input
        {...props}
        className="w-full rounded-xl border border-white/[0.08] bg-black/20 px-3.5 py-2.5 text-sm text-white transition placeholder:text-slate-600 focus:border-accent/60 focus:shadow-[0_0_0_4px_rgb(34_211_238_/_0.12)] focus:outline-none"
      />
    </label>
  );
}

export default function AuthLandingView({ onAuthenticated }) {
  const [tab, setTab] = useState("signin"); // "signin" | "signup"
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // null | "form" | "demo"
  const market = useLandingMarket();
  const rootRef = useRef(null);
  const authRef = useRef(null);
  const frame = useRef(0);

  const btc = market.coins?.find((c) => c.symbol === "BTC");
  const btcUp = btc ? btc.change_24h_pct >= 0 : undefined;
  const fear = market.fearGreed ? market.fearGreed.value <= 25 : false;

  // Spotlight follows the pointer through CSS variables: no React re-render per mouse move
  const onPointerMove = (e) => {
    const el = rootRef.current;
    if (!el || e.pointerType !== "mouse") return;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      const r = el.getBoundingClientRect();
      el.style.setProperty("--mx", `${e.clientX - r.left}px`);
      el.style.setProperty("--my", `${e.clientY - r.top}px`);
    });
  };
  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const submit = async (e, creds = { name, email, password }, kind = tab) => {
    e?.preventDefault();
    setError(null);
    setBusy(e ? "form" : "demo");
    try {
      const res =
        kind === "signup" ? await register(creds.name, creds.email, creds.password) : await login(creds.email, creds.password);
      onAuthenticated(res, { isNew: kind === "signup" });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  };

  const demoSignIn = () => {
    setTab("signin");
    setEmail(DEMO.email);
    setPassword(DEMO.password);
    submit(null, DEMO, "signin");
  };

  return (
    <LazyMotion features={domMax} strict>
      <MotionConfig reducedMotion="user">
        <div ref={rootRef} onPointerMove={onPointerMove} className="relative h-full overflow-hidden">
          <Atmosphere btcUp={btcUp} fear={fear} />

          <div className="relative h-full overflow-y-auto">
            <div className="mx-auto grid max-w-6xl gap-10 px-5 py-8 lg:grid-cols-[minmax(0,1fr)_400px] lg:gap-12 lg:py-12 xl:gap-16">
              {/* Left: story + live product preview */}
              <section className="flex min-w-0 flex-col">
                <m.div {...rise(0)}><Logo /></m.div>
                <m.span {...rise(0.05)} className="mt-9 inline-flex w-fit items-center gap-2 rounded-full border border-accent/25 bg-accent/[0.08] px-3 py-1 text-[11px] font-medium uppercase tracking-[0.14em] text-accent">
                  <Icon name="spark" className="h-3.5 w-3.5" /> Your personal crypto advisor
                </m.span>
                <m.h1 {...rise(0.1)} className="landing-title mt-5 font-semibold text-white">
                  AI Crypto Advisory, <br className="hidden sm:block" />
                  grounded in{" "}
                  <span className="whitespace-nowrap bg-gradient-to-r from-accent via-emerald-300 to-up bg-clip-text text-transparent">Live Market Data</span>
                </m.h1>
                <m.p {...rise(0.16)} className="mt-4 max-w-xl text-[15px] leading-relaxed text-slate-400">
                  A daily dashboard picked for your coins and style, and an advisor that answers in English or Hebrew from
                  real-time prices, news and sentiment. Every number comes from a tool, never from the model's memory.
                </m.p>

                {/* Phones: the auth card sits below the previews, so offer the two ways in up front */}
                <m.div {...rise(0.19)} className="mt-6 flex gap-2 lg:hidden">
                  <button onClick={demoSignIn} disabled={Boolean(busy)}
                    className="flex-1 rounded-xl bg-gradient-to-r from-accent to-accent-2 py-2.5 text-sm font-semibold text-obsidian disabled:opacity-50">
                    ⚡ {busy === "demo" ? "Opening…" : "Launch Demo"}
                  </button>
                  <button onClick={() => authRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })}
                    className="flex-1 rounded-xl border border-white/10 bg-white/[0.04] py-2.5 text-sm font-medium text-slate-200">
                    Sign in ↓
                  </button>
                </m.div>

                <m.div {...rise(0.22)} className="mt-7">
                  <TickerStrip coins={market.coins} fearGreed={market.fearGreed} />
                </m.div>

                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  <SentimentCard fearGreed={market.fearGreed} delay={0.3} />
                  <AllocationCard delay={0.38} />
                  <AgentCard coins={market.coins} fearGreed={market.fearGreed} delay={0.46} />
                </div>
              </section>

              {/* Right: auth */}
              <m.section ref={authRef} {...rise(0.2)} className="scroll-mt-4 space-y-4 lg:pt-12">
                <div className="rounded-2xl bg-gradient-to-b from-white/20 via-white/[0.06] to-accent/30 p-px shadow-2xl shadow-black/40">
                  <div className="rounded-[15px] bg-[#0B1120]/80 p-5 backdrop-blur-2xl sm:p-6">
                    <div className="relative grid grid-cols-2 gap-1 rounded-xl border border-white/[0.06] bg-black/25 p-1" role="tablist">
                      {[
                        ["signin", "Sign In"],
                        ["signup", "Create Account"],
                      ].map(([id, label]) => (
                        <button
                          key={id}
                          role="tab"
                          aria-selected={tab === id}
                          onClick={() => (setTab(id), setError(null))}
                          className={`relative rounded-lg py-2 text-sm font-medium transition-colors ${
                            tab === id ? "text-white" : "text-slate-500 hover:text-slate-300"
                          }`}
                        >
                          {tab === id && (
                            <m.span layoutId="auth-tab-pill" className="absolute inset-0 rounded-lg border border-white/10 bg-white/[0.08]"
                              transition={{ type: "spring", stiffness: 420, damping: 34 }} />
                          )}
                          <span className="relative">{label}</span>
                        </button>
                      ))}
                    </div>

                    <form onSubmit={submit} className="mt-5 space-y-4">
                      <AnimatePresence initial={false}>
                        {tab === "signup" && (
                          <m.div key="name" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }}
                            exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.25, ease: EASE }} className="overflow-hidden">
                            <Field label="Full name" value={name} onChange={(e) => setName(e.target.value)}
                              autoComplete="name" placeholder="e.g. Satoshi Nakamoto" required maxLength={60} />
                          </m.div>
                        )}
                      </AnimatePresence>
                      <Field label={tab === "signup" ? "Email" : "Email (or username)"} value={email}
                        onChange={(e) => setEmail(e.target.value)} type={tab === "signup" ? "email" : "text"}
                        autoComplete={tab === "signup" ? "email" : "username"} placeholder="you@example.com" required maxLength={254} />
                      <Field label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                        autoComplete={tab === "signup" ? "new-password" : "current-password"}
                        placeholder={tab === "signup" ? "At least 8 characters" : "Your password"} required
                        minLength={tab === "signup" ? 8 : 1} maxLength={72} />
                      {error && (
                        <p role="alert" className="rounded-lg border border-down/30 bg-down/10 px-3 py-2 text-xs text-red-300">{error}</p>
                      )}
                      <button
                        type="submit"
                        disabled={Boolean(busy)}
                        className="w-full rounded-xl bg-gradient-to-r from-accent to-accent-2 py-3 text-sm font-semibold text-obsidian shadow-lg shadow-accent/20 transition hover:brightness-110 active:scale-[0.99] disabled:opacity-50"
                      >
                        {busy === "form" ? "Please wait…" : tab === "signup" ? "Create Account" : "Sign In"}
                      </button>
                      <p className="h-4 text-center text-[11px] text-slate-500">
                        {tab === "signup" ? "Next: 3 quick questions to build your daily dashboard." : ""}
                      </p>
                    </form>
                  </div>
                </div>

                <div className="rounded-2xl border border-white/[0.07] bg-white/[0.02] p-4 backdrop-blur-sm">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                      <Icon name="user" className="h-4 w-4 text-accent" /> Evaluator access
                    </h2>
                    <span className="rounded-full border border-white/10 px-2 py-0.5 text-[10px] text-slate-400">seeded account</span>
                  </div>
                  <p className="mt-1 text-xs text-slate-400">Saved preferences, 2 chat threads and a portfolio, ready to explore.</p>
                  <div className="num mt-3 flex flex-wrap items-center gap-2 font-mono text-[11px]">
                    <span className="rounded-md border border-white/[0.08] bg-black/30 px-2 py-1 text-slate-300">{DEMO.email}</span>
                    <span className="rounded-md border border-white/[0.08] bg-black/30 px-2 py-1 text-slate-300">{DEMO.password}</span>
                  </div>
                  <button
                    onClick={demoSignIn}
                    disabled={Boolean(busy)}
                    className="group mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-accent/40 bg-accent/10 py-2.5 text-sm font-semibold text-accent transition hover:border-accent/70 hover:bg-accent/20 disabled:opacity-50"
                  >
                    <span aria-hidden="true">⚡</span>
                    {busy === "demo" ? "Opening the demo workspace…" : "Launch Demo Workspace"}
                    <Icon name="arrow" className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
                  </button>
                </div>

                <p className="text-center text-[11px] text-slate-600">Educational tool · Not financial advice</p>
              </m.section>
            </div>
          </div>
        </div>
      </MotionConfig>
    </LazyMotion>
  );
}
