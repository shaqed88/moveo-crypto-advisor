import { useEffect, useState } from "react";
import { t } from "../i18n.jsx";
import { ASSETS, CONTENT_TYPES, EXPERIENCE, HORIZON, INVESTOR_TYPES, MODES, RISK, isOnboarded, profileSummary } from "../profile";
import Icon from "./Icon";
import MultiChips from "./MultiChips";
import OptionCards from "./OptionCards";

const SECTIONS = [
  { key: "experience_level", title: "Experience", options: EXPERIENCE },
  { key: "risk_tolerance", title: "Risk tolerance", options: RISK },
  { key: "investment_horizon", title: "Horizon", options: HORIZON },
];

/** Slide-over drawer: edit profile + advisor mode. Saves on "Save changes". */
export default function ProfileDrawer({ open, username, profile, preferences, mode, onClose, onSave, onSignOut }) {
  const [draft, setDraft] = useState(profile);
  const [draftMode, setDraftMode] = useState(mode);
  const [prefs, setPrefs] = useState(preferences);

  // Reset the draft every time the drawer opens
  useEffect(() => {
    if (open) {
      setDraft(profile);
      setDraftMode(mode);
      setPrefs(preferences);
    }
  }, [open, profile, mode, preferences]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <div className={`fixed inset-0 z-40 ${open ? "" : "pointer-events-none"}`} aria-hidden={!open}>
      <div
        onClick={onClose}
        className={`absolute inset-0 bg-black/70 transition-opacity duration-200 ${open ? "opacity-100" : "opacity-0"}`}
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={t("My Profile")}
        className={`absolute top-0 end-0 flex h-full w-full max-w-md flex-col border-s border-line bg-obsidian shadow-2xl transition-[translate,visibility] duration-200 ${
          open ? "translate-x-0" : "invisible translate-x-full rtl:-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-white">{t("My Profile")}</h2>
            <p className="text-xs text-slate-500">
              {t("Signed in as")} <span className="text-slate-300">{username}</span> · {t("saved to your account")}
            </p>
            <p className="mt-2 inline-flex rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 text-[11px] font-medium text-accent">
              {profileSummary(profile, mode)}
            </p>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-white/5 hover:text-white" aria-label={t("Close")}>
            <Icon name="close" className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5">
          <section className="space-y-4 rounded-xl border border-line p-4">
            <h3 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">{t("Daily dashboard")}</h3>
            <div>
              <p className="mb-2 text-xs text-slate-400">{t("Assets I follow")}</p>
              <MultiChips name={t("Assets I follow")} options={ASSETS.map(({ value, label }) => ({ value, label }))}
                value={prefs.interested_assets} onChange={(v) => setPrefs((p) => ({ ...p, interested_assets: v }))} />
            </div>
            <div>
              <p className="mb-2 text-xs text-slate-400">{t("Investor type")}</p>
              <OptionCards compact cols="grid-cols-2" name={t("Investor type")} options={INVESTOR_TYPES} value={prefs.investor_type}
                onChange={(v) => setPrefs((p) => ({ ...p, investor_type: v }))} />
            </div>
            <div>
              <p className="mb-2 text-xs text-slate-400">{t("Content I want")}</p>
              <MultiChips name={t("Content I want")} options={CONTENT_TYPES.map(({ value, label }) => ({ value, label }))}
                value={prefs.content_types} onChange={(v) => setPrefs((p) => ({ ...p, content_types: v }))} />
            </div>
          </section>

          <section>
            <h3 className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">{t("Advisor mode")}</h3>
            <div className="grid grid-cols-2 gap-2 rounded-xl border border-line bg-surface-2 p-1">
              {MODES.map((m) => (
                <button
                  key={m.value}
                  onClick={() => setDraftMode(m.value)}
                  className={`rounded-lg px-3 py-2 text-start transition ${
                    draftMode === m.value ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <span className="block text-sm font-semibold">{t(m.label)}</span>
                  <span className={`block text-[11px] ${draftMode === m.value ? "text-indigo-100" : "text-slate-500"}`}>{t(m.hint)}</span>
                </button>
              ))}
            </div>
          </section>

          {SECTIONS.map((s) => (
            <section key={s.key}>
              <h3 className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-400">{t(s.title)}</h3>
              <OptionCards compact name={t(s.title)} options={s.options} value={draft[s.key]}
                onChange={(v) => setDraft((d) => ({ ...d, [s.key]: v }))} />
            </section>
          ))}

          <button
            onClick={onSignOut}
            className="inline-flex items-center gap-2 rounded-lg px-1 py-1 text-xs text-slate-500 hover:text-red-300"
          >
            <Icon name="logout" className="h-4 w-4" /> {t("Sign out")}
          </button>
        </div>

        <div className="flex gap-2 border-t border-line px-5 py-4">
          <button onClick={onClose} className="flex-1 rounded-xl border border-line px-4 py-2.5 text-sm text-slate-300 hover:border-line-strong">
            {t("Cancel")}
          </button>
          <button
            onClick={() => onSave(draft, draftMode, prefs)}
            disabled={!isOnboarded(prefs)}
            title={isOnboarded(prefs) ? undefined : t("Pick at least one asset, an investor type and one content type")}
            className="flex-1 rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-obsidian hover:brightness-110 disabled:opacity-40"
          >
            {t("Save changes")}
          </button>
        </div>
      </aside>
    </div>
  );
}
