import { useEffect, useState } from "react";
import { login, register } from "../api";
import Icon from "./Icon";
import AuthDialog from "./landing/AuthDialog";
import DashboardMockup from "./landing/DashboardMockup";
import Logo from "./Logo";
import LangToggle from "./LangToggle";
import { t } from "../i18n.jsx";

// Direct links: /#signup and /#login open the dialog on the right tab
const LINKS = { "#signup": "signup", "#login": "signin" };
const DEMO = { email: "demo@cryptoadvisor.ai", password: "Demo1234!" };

/** The public landing page. It makes no network request until someone signs in. */
export default function AuthLandingView({ onAuthenticated }) {
  const [auth, setAuth] = useState(() => LINKS[window.location.hash] || null); // null | "signin" | "signup": the dialog and its tab
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // null | "form" | "demo"

  useEffect(() => {
    // Used once: otherwise the dialog would open again after signing out
    if (LINKS[window.location.hash]) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  const show = (tab) => (setError(null), setAuth(tab));

  const submit = async (kind, creds, source = "form") => {
    setError(null);
    setBusy(source);
    try {
      const res = kind === "signup" ? await register(creds.name, creds.email, creds.password) : await login(creds.email, creds.password);
      onAuthenticated(res, { isNew: kind === "signup" });
    } catch (err) {
      setError(err.message);
      setAuth(kind); // the demo button on the page has no room for an error: show it in the dialog
    } finally {
      setBusy(null);
    }
  };
  const demoSignIn = () => submit("signin", DEMO, "demo");

  return (
    <div className="h-full overflow-y-auto overflow-x-hidden">
      <header className="sticky top-0 z-20 border-b border-line bg-obsidian/95">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <Logo compact narrow />
          <div className="flex items-center gap-1 sm:gap-2">
            <LangToggle className="me-1" />
            <button onClick={() => show("signin")}
              className="whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium text-slate-300 transition-colors hover:text-white sm:px-4">
              {t("Log In")}
            </button>
            <button onClick={() => show("signup")}
              className="whitespace-nowrap rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-obsidian transition hover:brightness-110 sm:px-4">
              {t("Sign Up")}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 pb-16 sm:px-6">
        <div className="mx-auto max-w-3xl pt-16 text-center sm:pt-24">
          <h1 className="landing-title text-balance font-semibold text-white">{t("Your Personal AI Crypto Advisor")}</h1>
          <p className="mx-auto mt-5 max-w-2xl text-pretty text-base leading-relaxed text-slate-400 sm:text-lg">
            {t("Daily insights, live market sentiment, and an AI advisor in English or Hebrew.")}
          </p>
          <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
            <button onClick={() => show("signup")}
              className="inline-flex w-full max-w-xs items-center justify-center gap-2 rounded-lg bg-accent px-7 py-3.5 text-base font-semibold text-obsidian transition hover:brightness-110 active:scale-[0.99] sm:w-auto">
              {t("Get Started")} <Icon name="arrow" className="h-4 w-4 rtl:rotate-180" />
            </button>
            <button onClick={demoSignIn} disabled={Boolean(busy)}
              className="inline-flex w-full max-w-xs items-center justify-center rounded-lg border border-line-strong px-6 py-3.5 text-base whitespace-nowrap font-medium text-slate-200 transition-colors hover:border-white/30 hover:text-white disabled:opacity-60 sm:w-[250px]">
              {busy === "demo" ? t("Opening the demo…") : t("Launch Demo Workspace")}
            </button>
          </div>
        </div>

        <div className="mt-14 sm:mt-16">
          <DashboardMockup />
        </div>
        <p className="mt-12 text-center text-xs text-slate-500">{t("Educational tool. Not financial advice.")}</p>
      </main>

      <AuthDialog tab={auth} onTab={show} onClose={() => setAuth(null)} onSubmit={submit} onDemo={demoSignIn}
        demo={DEMO} busy={busy} error={error} />
    </div>
  );
}
