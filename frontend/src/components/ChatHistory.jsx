import { t } from "../i18n.jsx";
import Icon from "./Icon";

function dayLabel(iso) {
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  return t(days <= 0 ? "Today" : days === 1 ? "Yesterday" : days < 7 ? "This week" : "Older");
}

/** Collapsible list of the user's saved chat threads (from the database). */
export default function ChatHistory({ open, sessions, activeId, onSelect, onNew, onDelete, onClose, disabled }) {
  const groups = [];
  for (const s of sessions) {
    const label = dayLabel(s.updated_at);
    if (groups.at(-1)?.label !== label) groups.push({ label, items: [] });
    groups.at(-1).items.push(s);
  }

  return (
    <>
      {/* Phone: the drawer floats over the chat with a backdrop */}
      {open && <div onClick={onClose} className="fixed inset-0 z-20 bg-black/60 md:hidden" />}
      <aside
        aria-label={t("Chat history")}
        className={`z-30 flex w-64 shrink-0 flex-col border-e border-line bg-obsidian transition-[margin] duration-200 max-md:fixed max-md:inset-y-0 max-md:start-0 ${
          open ? "ms-0" : "-ms-64"
        }`}
      >
        <div className="flex items-center gap-2 p-3">
          <button
            onClick={onNew}
            disabled={disabled}
            className="flex flex-1 items-center gap-2 rounded-xl border border-line bg-surface px-3 py-2 text-sm text-slate-200 transition hover:border-accent/50 disabled:opacity-40"
          >
            <Icon name="plus" className="h-4 w-4 text-accent" /> {t("New Chat")}
          </button>
          <button onClick={onClose} aria-label={t("Hide history")} className="rounded-lg p-2 text-slate-500 hover:bg-white/5 hover:text-slate-200">
            <Icon name="sidebar" className="h-4 w-4" />
          </button>
        </div>

        <nav className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
          {sessions.length === 0 && <p className="px-3 py-6 text-center text-xs text-slate-500">{t("No saved chats yet.")}</p>}
          {groups.map((g) => (
            <div key={g.label} className="mt-3 first:mt-0">
              <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">{g.label}</div>
              {g.items.map((s) => (
                <div
                  key={s.id}
                  className={`group flex items-center rounded-lg transition ${
                    s.id === activeId ? "bg-white/[0.07]" : "hover:bg-white/[0.04]"
                  }`}
                >
                  <button
                    onClick={() => onSelect(s.id)}
                    disabled={disabled}
                    dir="auto"
                    title={s.title}
                    className={`min-w-0 flex-1 truncate px-3 py-2 text-start text-[13px] ${
                      s.id === activeId ? "text-white" : "text-slate-400"
                    }`}
                  >
                    {s.title}
                  </button>
                  <button
                    onClick={() => onDelete(s.id)}
                    disabled={disabled}
                    aria-label={t("Delete chat: {title}", { title: s.title })}
                    className="me-1 rounded-md p-1.5 text-slate-500 opacity-0 transition group-hover:opacity-100 hover:bg-down/15 hover:text-red-300 focus:opacity-100"
                  >
                    <Icon name="trash" className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          ))}
        </nav>
      </aside>
    </>
  );
}
