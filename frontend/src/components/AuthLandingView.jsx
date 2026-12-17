import { useEffect, useState } from "react";
import { getTicker, login, register } from "../api";
import { changeClass, formatPct, formatUsd } from "../format";
import Icon from "./Icon";
import Logo from "./Logo";

const DEMO = { email: "demo@cryptoadvisor.ai", password: "Demo1234!" };

const PILLARS = [
  { icon: "home", title: "Your Daily Dashboard",
    text: "News, prices, an AI insight and a meme, picked for your coins and investor style. Vote 👍/👎 to tune it." },
  { icon: "pie", title: "Deterministic Portfolio Math",
    text: "Allocations are computed by code, to the cent. The AI explains them but never does the math." },
  { icon: "shield", title: "Zero-Hallucination Guardrails",
    text: "No invented numbers, no price predictions, no 10x hype. Rules enforced in code, not just asked for." },
];

function MiniTicker() {
  const [data, setData] = useState(null);
  useEffect(() => {
    getTicker().then(setData).catch(() => {});
  }, []);
  const fg = data?.fear_greed;
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-line bg-surface-2 px-4 py-2.5 text-xs">
      <span className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
        <span className="live-dot h-1.5 w-1.5 rounded-full bg-up" /> Live
      </span>
      {!data && <span className="text-slate-600">Loading market data…</span>}
      {data?.coins.map((c) => (
        <span key={c.id} className="num flex items-center gap-1.5">
          <span className="font-semibold text-slate-300">{c.symbol}</span>
          <span className="font-mono text-white">{formatUsd(c.price_usd)}</span>
          <span className={`font-mono ${changeClass(c.change_24h_pct)}`}>{formatPct(c.change_24h_pct)}</span>
        </span>
      ))}
      {fg && (
        <span className="num flex items-center gap-1.5">
          <span className="text-slate-500">Fear &amp; Greed</span>
          <span className="font-mono font-semibold text-white">{fg.value}</span>
          <span className="text-slate-400">{fg.classification}</span>
        </span>
      )}
    </div>
  );
}

function Field({ label, ...props }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-slate-400">{label}</span>
      <input
        {...props}
        className="w-full rounded-xl border border-line bg-surface-2 px-3.5 py-2.5 text-sm text-white placeholder:text-slate-600 focus:border-accent/60 focus:outline-none"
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
  const [busy, setBusy] = useState(false);

  const submit = async (e, creds = { name, email, password }, kind = tab) => {
    e?.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res =
        kind === "signup" ? await register(creds.name, creds.email, creds.password) : await login(creds.email, creds.password);
      onAuthenticated(res, { isNew: kind === "signup" });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const demoSignIn = () => {
    setTab("signin");
    setEmail(DEMO.email);
    setPassword(DEMO.password);
    submit(null, DEMO, "signin");
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-8 lg:grid-cols-[minmax(0,1fr)_420px] lg:gap-14 lg:py-14">
        {/* Left: value proposition */}
        <section className="flex flex-col">
          <Logo />
          <span className="mt-10 inline-flex w-fit items-center gap-2 rounded-full border border-accent/30 bg-accent/10 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.14em] text-accent">
            <Icon name="spark" className="h-3.5 w-3.5" /> Your personal crypto advisor
          </span>
          <h1 className="mt-5 text-4xl font-semibold leading-tight tracking-tight text-white sm:text-5xl">
            AI Crypto Advisory,{" "}
            <span className="bg-gradient-to-r from-accent to-accent-2 bg-clip-text text-transparent">
              Grounded in Live Market Data
            </span>
          </h1>
          <p className="mt-4 max-w-xl text-base leading-relaxed text-slate-400">
            Ask in plain language, in English or Hebrew. Get clear, honest answers built from real-time prices,
            news and sentiment, matched to your experience and risk tolerance.
          </p>
          <div className="mt-6">
            <MiniTicker />
          </div>
          <div className="mt-8 grid gap-3 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
            {PILLARS.map((p) => (
              <div key={p.title} className="card p-4">
                <span className="grid h-9 w-9 place-items-center rounded-lg bg-white/5 text-accent">
                  <Icon name={p.icon} className="h-5 w-5" />
                </span>
                <h3 className="mt-3 text-sm font-semibold text-white">{p.title}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{p.text}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Right: auth */}
        <section className="space-y-4 lg:pt-14">
          <div className="card p-5 sm:p-6">
            <div className="grid grid-cols-2 gap-1 rounded-xl border border-line bg-surface-2 p-1" role="tablist">
              {[
                ["signin", "Sign In"],
                ["signup", "Create Account"],
              ].map(([id, label]) => (
                <button
                  key={id}
                  role="tab"
                  aria-selected={tab === id}
                  onClick={() => (setTab(id), setError(null))}
                  className={`rounded-lg py-2 text-sm font-medium transition ${
                    tab === id ? "bg-white/[0.08] text-white" : "text-slate-500 hover:text-slate-300"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <form onSubmit={submit} className="mt-5 space-y-4">
              {tab === "signup" && (
                <Field label="Full name" value={name} onChange={(e) => setName(e.target.value)}
                  autoComplete="name" placeholder="e.g. Satoshi Nakamoto" required maxLength={60} />
              )}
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
                disabled={busy}
                className="w-full rounded-xl bg-gradient-to-r from-accent to-accent-2 py-3 text-sm font-semibold text-obsidian transition hover:brightness-110 disabled:opacity-50"
              >
                {busy ? "Please wait…" : tab === "signup" ? "Create Account" : "Sign In"}
              </button>
              {tab === "signup" && (
                <p className="text-center text-[11px] text-slate-500">Next: 3 quick questions to build your daily dashboard.</p>
              )}
            </form>
          </div>

          <div className="card border-dashed p-5">
            <div className="flex items-center gap-2">
              <Icon name="user" className="h-4 w-4 text-accent" />
              <h2 className="text-sm font-semibold text-white">Evaluator / Demo Access</h2>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              A real account in the database with saved preferences, 2 chat threads and a saved portfolio.
            </p>
            <dl className="num mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-lg bg-surface-2 px-3 py-2 font-mono text-xs">
              <dt className="text-slate-500">email</dt>
              <dd className="text-slate-200">{DEMO.email}</dd>
              <dt className="text-slate-500">password</dt>
              <dd className="text-slate-200">{DEMO.password}</dd>
            </dl>
            <button
              onClick={demoSignIn}
              disabled={busy}
              className="mt-3 w-full rounded-xl border border-accent/40 bg-accent/10 py-2.5 text-sm font-medium text-accent transition hover:bg-accent/20 disabled:opacity-50"
            >
              Fill &amp; Sign In as Demo User
            </button>
          </div>

          <p className="text-center text-[11px] text-slate-600">Educational tool · Not financial advice</p>
        </section>
      </div>
    </div>
  );
}
