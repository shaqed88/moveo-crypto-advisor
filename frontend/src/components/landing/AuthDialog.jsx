import { useEffect, useRef, useState } from "react";
import Icon from "../Icon";
import { t } from "../../i18n.jsx";

function Field({ label, ...props }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-slate-400">{label}</span>
      <input
        {...props}
        className="w-full rounded-lg border border-line-strong bg-obsidian px-3.5 py-2.5 text-[15px] text-white transition-colors placeholder:text-slate-600 focus:border-accent focus:outline-none"
      />
    </label>
  );
}

/**
 * Sign In / Create Account in a native <dialog>: the browser handles the focus trap, Escape,
 * the inert page behind it and returning focus to the button that opened it.
 */
export default function AuthDialog({ tab, onTab, onClose, onSubmit, onDemo, demo, busy, error }) {
  const ref = useRef(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const signup = tab === "signup";
  const open = Boolean(tab);

  useEffect(() => {
    const el = ref.current;
    if (open && !el.open) {
      el.showModal();
      el.querySelector("input")?.focus(); // type right away instead of landing on the close button
    }
    if (!open && el.open) el.close();
  }, [open]);

  const submit = (e) => {
    e.preventDefault();
    onSubmit(tab, { name, email, password });
  };

  return (
    <dialog
      ref={ref}
      aria-labelledby="auth-title"
      onClose={onClose}
      onMouseDown={(e) => e.target === ref.current && ref.current.close()}
      className="auth-dialog m-auto max-h-[calc(100dvh-1.5rem)] w-[min(420px,calc(100vw-1.5rem))] overflow-y-auto rounded-2xl border border-line-strong bg-surface p-0 text-slate-100 shadow-2xl shadow-black/60"
    >
      <div className="p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3">
          <h2 id="auth-title" className="text-lg font-semibold tracking-tight text-white">
            {signup ? t("Create your account") : t("Welcome back")}
          </h2>
          <button type="button" onClick={() => ref.current.close()} aria-label={t("Close")}
            className="-me-1.5 rounded-lg p-1.5 text-slate-400 hover:bg-white/5 hover:text-white">
            <Icon name="close" className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 grid grid-cols-2 border-b border-line" role="tablist" aria-label={t("Account")}>
          {[["signin", t("Sign In")], ["signup", t("Create Account")]].map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => onTab(id)}
              className={`-mb-px border-b-2 py-2.5 text-sm font-medium transition-colors ${
                tab === id ? "border-accent text-white" : "border-transparent text-slate-400 hover:text-slate-200"}`}>
              {label}
            </button>
          ))}
        </div>

        <form onSubmit={submit} className="mt-5 space-y-4">
          {signup && (
            <Field label={t("Full name")} dir="auto" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name"
              placeholder={t("e.g. Satoshi Nakamoto")} required maxLength={60} />
          )}
          <Field label={signup ? t("Email") : t("Email (or username)")} value={email} onChange={(e) => setEmail(e.target.value)}
            dir="ltr" type={signup ? "email" : "text"} autoComplete={signup ? "email" : "username"} placeholder="you@example.com" required maxLength={254} />
          <Field label={t("Password")} type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            dir="ltr" autoComplete={signup ? "new-password" : "current-password"} placeholder={signup ? t("At least 8 characters") : t("Your password")}
            required minLength={signup ? 8 : 1} maxLength={72} />
          {error && <p role="alert" className="rounded-lg border border-down/30 bg-down/10 px-3 py-2 text-xs text-red-300">{t(error)}</p>}
          <button type="submit" disabled={Boolean(busy)}
            className="w-full rounded-lg bg-accent py-2.5 text-sm font-semibold text-obsidian transition hover:brightness-110 active:scale-[0.99] disabled:opacity-50">
            {busy === "form" ? t("Please wait…") : signup ? t("Create Account") : t("Sign In")}
          </button>
          {signup && <p className="text-center text-xs text-slate-500">{t("Next: a short quiz to build your daily dashboard.")}</p>}
        </form>
      </div>

      <div className="border-t border-line bg-surface-2 p-5 sm:px-6">
        <p className="text-sm font-medium text-white">{t("Just reviewing?")}</p>
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          {t("Open a ready account with preferences, chats and a saved portfolio.")}
        </p>
        <button type="button" onClick={onDemo} disabled={Boolean(busy)}
          className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg border border-accent/40 bg-accent/10 py-2.5 text-sm font-semibold text-accent transition hover:border-accent/70 hover:bg-accent/20 disabled:opacity-50">
          {busy === "demo" ? t("Opening the demo workspace…") : t("Launch Demo Workspace")}
          <Icon name="arrow" className="h-4 w-4 rtl:rotate-180" />
        </button>
        <p dir="ltr" className="mt-2.5 text-center font-mono text-[11px] text-slate-500">
          {demo.email} / {demo.password}
        </p>
      </div>
    </dialog>
  );
}
