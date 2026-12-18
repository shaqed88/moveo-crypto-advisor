import { t } from "../i18n.jsx";
import { profileSummary } from "../profile";
import Icon from "./Icon";
import LangToggle from "./LangToggle";
import Logo from "./Logo";

const TABS = [
  { id: "dashboard", label: "Daily Dashboard", short: "Today", icon: "home" },
  { id: "market", label: "Market & News", short: "Market", icon: "news" },
  { id: "advisor", label: "AI Advisor", short: "Advisor", icon: "spark", primary: true },
  { id: "portfolio", label: "Portfolio Simulator", short: "Portfolio", icon: "pie" },
];

export default function Navbar({ view, onView, profile, mode, onOpenProfile, onNewChat, onOpenSystem }) {
  return (
    <header className="border-b border-line bg-obsidian/90 backdrop-blur">
      <div className="mx-auto grid max-w-[1400px] grid-cols-[1fr_auto] items-center gap-3 px-4 py-2.5 md:grid-cols-[1fr_auto_1fr] md:px-6">
        <Logo compact narrow />

        {/* Center tabs: own full-width row on phones, short labels until there is room (xl) */}
        <nav
          aria-label={t("Main")}
          className="order-last col-span-2 flex items-center justify-center gap-1 rounded-xl border border-line bg-surface-2 p-1 md:order-none md:col-span-1"
        >
          {TABS.map((tab) => {
            const active = view === tab.id;
            if (tab.primary) {
              return (
                <button
                  key={tab.id}
                  onClick={() => onView(tab.id)}
                  aria-current={active ? "page" : undefined}
                  className={`mx-0.5 inline-flex shrink-0 items-center whitespace-nowrap gap-1.5 rounded-lg px-3.5 py-1.5 text-sm font-semibold transition sm:px-4 ${
                    active
                      ? "bg-accent text-obsidian shadow-md shadow-accent/20"
                      : "bg-accent/10 text-accent hover:bg-accent/15"
                  }`}
                >
                  <Icon name={tab.icon} className="h-4 w-4" />
                  <span className="hidden xl:inline">{t(tab.label)}</span>
                  <span className="xl:hidden">{t(tab.short)}</span>
                </button>
              );
            }
            return (
              <button
                key={tab.id}
                onClick={() => onView(tab.id)}
                aria-current={active ? "page" : undefined}
                className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-medium transition sm:px-3 sm:text-sm ${
                  active ? "bg-white/[0.06] text-white" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon name={tab.icon} className="hidden h-4 w-4 sm:block" />
                <span className="hidden xl:inline">{t(tab.label)}</span>
                <span className="xl:hidden">{t(tab.short)}</span>
              </button>
            );
          })}
        </nav>

        <div className="flex items-center justify-end gap-2">
          <LangToggle />
          <button
            onClick={onOpenSystem}
            title={t("System & guardrails")}
            aria-label={t("System & guardrails")}
            className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-line text-slate-400 transition hover:border-line-strong hover:text-white"
          >
            <Icon name="activity" className="h-4 w-4" />
          </button>
          {/* Short label; the full profile is in the hover hint and in the drawer it opens */}
          <button
            onClick={onOpenProfile}
            title={`${profileSummary(profile, mode)} · ${t("click to edit")}`}
            aria-label={t("My Profile")}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-line-strong bg-surface px-1.5 py-1 text-xs font-medium text-slate-200 transition hover:border-accent/50 hover:text-white lg:pe-2.5"
          >
            <span className="grid h-6 w-6 place-items-center rounded-full bg-accent/15 text-accent">
              <Icon name="user" className="h-3.5 w-3.5" />
            </span>
            <span className="hidden lg:inline">{t("My Profile")}</span>
            <svg viewBox="0 0 12 12" className="hidden h-3 w-3 text-slate-500 lg:block" aria-hidden="true">
              <path d="M3 4.5 6 7.5 9 4.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
          </button>
          <button
            onClick={onNewChat}
            title={t("New Chat")}
            aria-label={t("New Chat")}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-line px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-line-strong hover:text-white"
          >
            <Icon name="plus" className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">{t("New Chat")}</span>
          </button>
        </div>
      </div>
    </header>
  );
}
