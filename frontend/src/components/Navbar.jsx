import { profileSummary } from "../profile";
import Icon from "./Icon";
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
        <Logo />

        {/* Center tabs: own full-width row on phones, short labels until there is room (xl) */}
        <nav
          aria-label="Main"
          className="order-last col-span-2 flex items-center justify-center gap-1 rounded-xl border border-line bg-surface-2 p-1 md:order-none md:col-span-1"
        >
          {TABS.map((t) => {
            const active = view === t.id;
            if (t.primary) {
              return (
                <button
                  key={t.id}
                  onClick={() => onView(t.id)}
                  aria-current={active ? "page" : undefined}
                  className={`mx-0.5 inline-flex shrink-0 items-center whitespace-nowrap gap-1.5 rounded-lg px-3.5 py-1.5 text-sm font-semibold transition sm:px-4 ${
                    active
                      ? "bg-gradient-to-r from-accent to-accent-2 text-obsidian shadow-md shadow-accent/20"
                      : "bg-accent/10 text-accent hover:bg-accent/15"
                  }`}
                >
                  <Icon name={t.icon} className="h-4 w-4" />
                  <span className="hidden xl:inline">{t.label}</span>
                  <span className="xl:hidden">{t.short}</span>
                </button>
              );
            }
            return (
              <button
                key={t.id}
                onClick={() => onView(t.id)}
                aria-current={active ? "page" : undefined}
                className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-medium transition sm:px-3 sm:text-sm ${
                  active ? "bg-white/[0.06] text-white" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon name={t.icon} className="hidden h-4 w-4 sm:block" />
                <span className="hidden xl:inline">{t.label}</span>
                <span className="xl:hidden">{t.short}</span>
              </button>
            );
          })}
        </nav>

        <div className="flex items-center justify-end gap-2">
          <button
            onClick={onOpenSystem}
            title="System & guardrails"
            aria-label="System & guardrails"
            className="grid h-8 w-8 place-items-center rounded-full border border-line text-slate-400 transition hover:border-line-strong hover:text-white"
          >
            <Icon name="activity" className="h-4 w-4" />
          </button>
          <button
            onClick={onOpenProfile}
            title="Edit profile & advisor mode"
            className="flex max-w-[200px] items-center gap-2 rounded-full border border-line bg-surface p-1 lg:pr-3 xl:max-w-[300px] text-xs text-slate-300 transition hover:border-line-strong hover:text-white"
          >
            <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-white/5 text-slate-400">
              <Icon name="user" className="h-3.5 w-3.5" />
            </span>
            <span className="hidden truncate lg:inline">{profileSummary(profile, mode)}</span>
          </button>
          <button
            onClick={onNewChat}
            title="New chat"
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-line px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-line-strong hover:text-white"
          >
            <Icon name="plus" className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">New Chat</span>
          </button>
        </div>
      </div>
    </header>
  );
}
