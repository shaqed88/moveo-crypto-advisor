import { t } from "./i18n.jsx";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  AUTH_EXPIRED_EVENT,
  deleteSession,
  getMe,
  getMessages,
  getTicker,
  listSessions,
  saveProfile,
  streamChat,
  token,
} from "./api";
import AuthLandingView from "./components/AuthLandingView";
import ChatView from "./components/ChatView";
import DashboardView from "./components/dashboard/DashboardView";
import MarketNewsView from "./components/MarketNewsView";
import Navbar from "./components/Navbar";
import PortfolioView from "./components/PortfolioView";
import ProfileDrawer from "./components/ProfileDrawer";
import ProfileSetup from "./components/ProfileSetup";
import GuardrailsModal from "./components/GuardrailsModal";
import { isOnboarded } from "./profile";

/** A saved DB message -> the shape the chat renders. */
const fromDb = (m) => ({
  id: `db-${m.id}`,
  role: m.role,
  text: m.content,
  tools: (m.tool_steps || []).map((t, i) => ({ id: i, label: t.label, summary: t.summary, status: t.ok ? "done" : "failed" })),
  news: m.attachments?.news || [],
  allocation: m.attachments?.allocation || null,
  // Generative UI: quant widgets the agent produced (saved with the message)
  risk: m.attachments?.risk || null,
  backtest: m.attachments?.backtest || null,
  stress: m.attachments?.stress || null,
  followups: m.suggested_followups || [],
  trace: m.trace || null,
});

export default function App() {
  // undefined = still checking the saved token, null = signed out
  const [user, setUser] = useState(token.get() ? undefined : null);
  // Onboarding shows after the first sign-in, until the dashboard quiz is answered (saved in the DB)
  const signedIn = Boolean(user);
  const [onboarding, setOnboarding] = useState(false);

  const [view, setView] = useState("dashboard"); // "dashboard" | "market" | "advisor" | "portfolio"
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [systemOpen, setSystemOpen] = useState(false);
  const [fearGreed, setFearGreed] = useState(null);

  const [sessions, setSessions] = useState([]);
  const [activeId, setActiveId] = useState(null); // null = a new, unsaved chat
  // {id, role, text, tools: [{id,label,status,summary}], news, allocation, followups, error, streaming}
  const [messages, setMessages] = useState([]);
  const [loadingChat, setLoadingChat] = useState(false);
  const [busy, setBusy] = useState(false);
  const abortRef = useRef(null);

  const signOut = useCallback(() => {
    abortRef.current?.abort();
    token.clear();
    setUser(null);
    setSessions([]);
    setMessages([]);
    setActiveId(null);
    setDrawerOpen(false);
    setOnboarding(false);
  }, []);

  // Restore the session from a saved token; any 401 anywhere signs out.
  useEffect(() => {
    if (token.get())
      getMe()
        .then((u) => {
          setUser(u);
          setOnboarding(!isOnboarded(u.preferences));
        })
        .catch(signOut);
    window.addEventListener(AUTH_EXPIRED_EVENT, signOut);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, signOut);
  }, [signOut]);

  const refreshSessions = useCallback(() => listSessions().then(setSessions).catch(() => {}), []);
  useEffect(() => {
    if (user) refreshSessions();
  }, [user?.username, refreshSessions]); // eslint-disable-line react-hooks/exhaustive-deps

  // Fear & Greed feeds the gauge and the welcome card (server caches it for 5 min)
  useEffect(() => {
    if (!signedIn) return undefined; // the landing page makes no requests
    const load = () => getTicker().then((d) => setFearGreed(d.fear_greed)).catch(() => {});
    load();
    const id = setInterval(load, 300_000);
    return () => clearInterval(id);
  }, [signedIn]);

  const onAuthenticated = (res) => {
    token.set(res.token);
    setUser(res.user);
    setOnboarding(!isOnboarded(res.user.preferences));
    setView("dashboard");
  };

  const newChat = () => {
    if (busy) return;
    setActiveId(null);
    setMessages([]);
    setView("advisor");
  };

  const selectSession = async (id) => {
    if (busy || id === activeId) return;
    setActiveId(id);
    setLoadingChat(true);
    try {
      setMessages((await getMessages(id)).map(fromDb));
    } catch {
      setMessages([]);
      refreshSessions();
    } finally {
      setLoadingChat(false);
    }
  };

  const removeSession = async (id) => {
    if (!window.confirm(t("Delete this chat? This can't be undone."))) return;
    await deleteSession(id).catch(() => {});
    setSessions((s) => s.filter((x) => x.id !== id));
    if (id === activeId) newChat();
  };

  // Update the last (assistant) message immutably
  const patchLast = (fn) =>
    setMessages((prev) => {
      const next = [...prev];
      next[next.length - 1] = fn(next[next.length - 1]);
      return next;
    });

  /** fresh = start a new thread (used by "Ask AI" buttons on the other tabs). */
  const send = async (text, { fresh = false } = {}) => {
    if (!text.trim() || busy) return;
    setBusy(true);
    const sessionId = fresh ? null : activeId;
    if (fresh) setActiveId(null);
    const now = Date.now();
    const turn = [
      { id: now, role: "user", text },
      { id: now + 1, role: "assistant", text: "", tools: [], news: [], allocation: null, followups: [], streaming: true },
    ];
    setMessages((prev) => (fresh ? turn : [...prev, ...turn]));

    const controller = new AbortController();
    abortRef.current = controller;

    const onEvent = (ev) => {
      switch (ev.type) {
        case "session": // the server created (or confirmed) the thread
          setActiveId(ev.session.id);
          setSessions((s) => (s.some((x) => x.id === ev.session.id) ? s : [{ ...ev.session, updated_at: new Date().toISOString() }, ...s]));
          break;
        case "text":
          patchLast((m) => ({ ...m, text: m.text + ev.text }));
          break;
        case "tool_start":
          patchLast((m) => ({ ...m, tools: [...m.tools, { id: ev.id, label: ev.label, status: "running" }] }));
          break;
        case "tool_end":
          patchLast((m) => ({
            ...m,
            tools: m.tools.map((t) => (t.id === ev.id ? { ...t, status: ev.ok ? "done" : "failed", summary: ev.summary } : t)),
          }));
          break;
        case "news":
          patchLast((m) => {
            const seen = new Set(m.news.map((a) => a.url));
            return { ...m, news: [...m.news, ...ev.articles.filter((a) => !seen.has(a.url))] };
          });
          break;
        case "allocation":
          patchLast((m) => ({ ...m, allocation: ev.allocation }));
          break;
        case "risk":
        case "backtest":
        case "stress": // quant engine results -> rich cards inside the answer
          patchLast((m) => ({ ...m, [ev.type]: ev[ev.type] }));
          break;
        case "followups":
          patchLast((m) => ({ ...m, followups: ev.items }));
          break;
        case "trace": // "How I got this": model, tool timings, latency, cost
          patchLast((m) => ({ ...m, trace: ev.trace }));
          break;
        case "profile": // the agent learned something from the chat (the server saved it)
          setUser((u) => ({ ...u, profile: { ...u.profile, ...ev.profile } }));
          break;
        case "error":
          patchLast((m) => ({ ...m, error: ev.message }));
          break;
        default:
          break;
      }
    };

    try {
      await streamChat({ sessionId, message: text, mode: user.advisor_mode }, onEvent, controller.signal);
    } catch (err) {
      if (err.name !== "AbortError") patchLast((m) => ({ ...m, error: err.message }));
    } finally {
      patchLast((m) => ({ ...m, streaming: false }));
      setBusy(false);
      refreshSessions(); // new order by last activity, or a failed new thread removed
    }
  };

  /** "Ask AI" / "Analyze with AI" on the other tabs: open a fresh chat and send. */
  const askAI = (text) => {
    if (busy) return;
    setView("advisor");
    send(text, { fresh: true });
  };

  const updateProfile = async (profile, mode, preferences) => {
    const updated = await saveProfile({ ...profile, ...preferences, advisor_mode: mode });
    setUser(updated);
    setDrawerOpen(false);
  };

  // --- screens ----------------------------------------------------------------
  if (user === undefined) {
    return <div className="grid h-full place-items-center text-sm text-slate-500">{t("Loading your workspace…")}</div>;
  }
  if (user === null) return <AuthLandingView onAuthenticated={onAuthenticated} />;
  if (onboarding) {
    return (
      <ProfileSetup
        name={user.name || user.username}
        initialPreferences={user.preferences}
        initialProfile={user.profile}
        onSave={async (patch) => setUser(await saveProfile(patch))}
        onDone={() => {
          setOnboarding(false);
          setView("dashboard");
        }}
      />
    );
  }

  return (
    <div className="flex h-full flex-col">
      <Navbar
        view={view}
        onView={setView}
        profile={user.profile}
        mode={user.advisor_mode}
        onOpenProfile={() => setDrawerOpen(true)}
        onOpenSystem={() => setSystemOpen(true)}
        onNewChat={newChat}
      />

      <main className="min-h-0 flex-1">
        {/* The chat stays mounted so a running answer survives a tab switch */}
        <div className={view === "advisor" ? "h-full" : "hidden"}>
          <ChatView
            user={user}
            fearGreed={fearGreed}
            messages={messages}
            busy={busy}
            loading={loadingChat}
            onSend={send}
            sessions={sessions}
            activeId={activeId}
            onSelectSession={selectSession}
            onNewChat={newChat}
            onDeleteSession={removeSession}
          />
        </div>
        {view === "dashboard" && <DashboardView user={user} onAsk={askAI} onOpenMarket={() => setView("market")} />}
        {view === "market" && <MarketNewsView fearGreed={fearGreed} onAsk={askAI} />}
        {view === "portfolio" && <PortfolioView defaultRisk={user.profile.risk_tolerance} onAnalyze={askAI} />}
      </main>

      <ProfileDrawer
        open={drawerOpen}
        username={user.email || user.username}
        profile={user.profile}
        preferences={user.preferences}
        mode={user.advisor_mode}
        onClose={() => setDrawerOpen(false)}
        onSave={updateProfile}
        onSignOut={signOut}
      />
      <GuardrailsModal open={systemOpen} onClose={() => setSystemOpen(false)} />
    </div>
  );
}
