import { useEffect, useRef, useState } from "react";
import { riskLabel } from "../profile";
import ChatHistory from "./ChatHistory";
import CommitteeModal from "./CommitteeModal";
import Icon from "./Icon";
import MessageBubble from "./MessageBubble";

function starterCards(profile, fearGreed) {
  const risk = profile.risk_tolerance;
  const amount = { low: "$1,000", medium: "$5,000", high: "$10,000" }[risk] || "$1,000";
  return [
    {
      icon: "pulse",
      title: "Market Pulse Today",
      text: fearGreed
        ? `Why BTC & ETH are moving and what today's news says. Mood: ${fearGreed.classification} (${fearGreed.value}).`
        : "See why BTC & ETH are moving and what today's news says.",
      prompt: "Give me today's market pulse: why are BTC and ETH moving, and what does the latest news say?",
    },
    {
      icon: "pie",
      title: "Build My Strategy",
      text: "Get a step-by-step portfolio plan matched to your risk level.",
      prompt: risk
        ? `Build me a step-by-step ${risk}-risk strategy for ${amount}, including how to buy in over time.`
        : "Help me build a crypto portfolio strategy that fits me.",
    },
    {
      icon: "book",
      title: "Learn the Basics",
      text: "Understand crypto, DCA, and risk management without jargon.",
      prompt: "Teach me the basics without jargon: what crypto is, how DCA works, and how to manage risk.",
    },
    {
      icon: "search",
      title: "Analyze a Specific Coin",
      text: "Deep dive into any token's live metrics and sentiment.",
      fill: "Give me a deep dive on ", // the user types the coin name
    },
  ];
}

function WelcomeCard({ user, fearGreed, onPick, onFill }) {
  const tone = riskLabel(user.profile.risk_tolerance);
  return (
    <div className="flex min-h-full flex-col items-center justify-center py-6">
      <div className="card w-full max-w-[680px] p-6 sm:p-8">
        <div className="flex items-start gap-4">
          <span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-accent text-obsidian shadow-lg shadow-accent/10">
            <Icon name="spark" className="h-6 w-6" />
          </span>
          <div>
            <h1 className="text-xl font-semibold text-white sm:text-2xl">Hi {user.username}! 👋</h1>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
              I'm your personal Crypto Advisor
              {tone ? (
                <>
                  {" "}— tailored to your <span className="font-medium text-slate-200">{tone}</span> risk profile
                </>
              ) : null}
              . Ask me anything in plain language, in English or עברית, or choose a starting path below:
            </p>
          </div>
        </div>

        <div className="mt-6 grid gap-3 sm:grid-cols-2">
          {starterCards(user.profile, fearGreed).map((c) => (
            <button
              key={c.title}
              onClick={() => (c.fill ? onFill(c.fill) : onPick(c.prompt))}
              className="group rounded-xl border border-line bg-surface-2 p-4 text-left transition hover:-translate-y-0.5 hover:border-accent/50 hover:bg-accent/[0.04]"
            >
              <span className="grid h-9 w-9 place-items-center rounded-lg bg-accent/10 text-accent transition group-hover:bg-accent/20">
                <Icon name={c.icon} className="h-5 w-5" />
              </span>
              <span className="mt-3 block text-sm font-semibold text-white">{c.title}</span>
              <span className="mt-1 block text-xs leading-relaxed text-slate-400">{c.text}</span>
            </button>
          ))}
        </div>

        <p className="mt-5 text-center text-[11px] text-slate-600">
          Every number is fetched live · Not financial advice · Crypto is highly volatile
        </p>
      </div>
    </div>
  );
}

export default function ChatView({
  user, fearGreed, messages, busy, loading, onSend,
  sessions, activeId, onSelectSession, onNewChat, onDeleteSession,
}) {
  const [input, setInput] = useState("");
  const [committee, setCommittee] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(() => window.innerWidth >= 1024);
  const bottomRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    bottomRef.current?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "end" });
  }, [messages]);

  const submit = (text) => {
    if (!text.trim() || busy) return;
    onSend(text.trim());
    setInput("");
  };

  const fill = (text) => {
    setInput(text);
    requestAnimationFrame(() => {
      inputRef.current?.focus();
      inputRef.current?.setSelectionRange(text.length, text.length);
    });
  };

  const closeOnPhone = () => window.innerWidth < 768 && setHistoryOpen(false);
  const lastAssistant = messages.findLastIndex((m) => m.role === "assistant");

  return (
    <div className="flex h-full min-h-0">
      <ChatHistory
        open={historyOpen}
        sessions={sessions}
        activeId={activeId}
        disabled={busy}
        onClose={() => setHistoryOpen(false)}
        onNew={() => (onNewChat(), closeOnPhone())}
        onSelect={(id) => (onSelectSession(id), closeOnPhone())}
        onDelete={onDeleteSession}
      />

      <section className="relative flex min-w-0 flex-1 flex-col">
        {!historyOpen && (
          <button
            onClick={() => setHistoryOpen(true)}
            className="absolute top-3 left-3 z-10 inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs text-slate-400 hover:text-white"
          >
            <Icon name="sidebar" className="h-4 w-4" /> History
          </button>
        )}

        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto h-full max-w-[820px] px-4 py-8 sm:px-6">
            {loading ? (
              <div className="space-y-4 pt-10">
                {[70, 90, 60].map((w) => (
                  <div key={w} className="h-4 animate-pulse rounded bg-white/5" style={{ width: `${w}%` }} />
                ))}
              </div>
            ) : messages.length === 0 ? (
              <WelcomeCard user={user} fearGreed={fearGreed} onPick={submit} onFill={fill} />
            ) : (
              <div className="space-y-8 pt-6">
                {messages.map((m, i) => (
                  <MessageBubble key={m.id} message={m} showFollowups={i === lastAssistant && !busy} onFollowup={submit} />
                ))}
                <div ref={bottomRef} />
              </div>
            )}
          </div>
        </div>

        <div className="border-t border-line bg-obsidian">
          <div className="mx-auto max-w-[820px] px-4 pt-3 pb-4 sm:px-6">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                submit(input);
              }}
              className="flex items-end gap-2 rounded-xl border border-line-strong bg-surface p-1.5 focus-within:border-accent/50"
            >
              <button
                type="button"
                onClick={() => setCommittee(true)}
                title="Deep Committee Analysis: Bull vs Bear vs Quant"
                className="flex h-11 shrink-0 items-center gap-1.5 rounded-xl border border-accent-2/40 bg-accent-2/10 px-3 text-xs font-medium text-indigo-200 transition hover:bg-accent-2/20"
              >
                <Icon name="scale" className="h-4 w-4" />
                <span className="hidden sm:inline">Committee</span>
              </button>
              <textarea
                ref={inputRef}
                dir="auto"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    submit(input);
                  }
                }}
                rows={1}
                placeholder="Ask anything about crypto…"
                className="max-h-40 min-h-[44px] min-w-0 flex-1 resize-none bg-transparent px-3 py-3 text-[15px] text-white placeholder:text-slate-500 focus:outline-none focus-visible:outline-none"
              />
              <button
                type="submit"
                aria-label="Send"
                disabled={busy || !input.trim()}
                className="grid h-11 w-11 place-items-center rounded-xl bg-accent text-obsidian transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-30"
              >
                {busy ? (
                  <span className="h-4 w-4 animate-spin rounded-full border-2 border-obsidian border-t-transparent" />
                ) : (
                  <Icon name="arrow" className="h-5 w-5" />
                )}
              </button>
            </form>
            <p className="mt-2 text-center text-[11px] text-slate-600">
              Educational tool · Not financial advice · Crypto is highly volatile
            </p>
          </div>
        </div>
      </section>
      {committee && <CommitteeModal coin="BTC" onClose={() => setCommittee(false)} onAsk={(t) => submit(t)} />}
    </div>
  );
}
