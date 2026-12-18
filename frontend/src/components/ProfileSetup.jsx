import { t } from "../i18n.jsx";
import { useState } from "react";
import {
  ASSETS,
  CONTENT_TYPES,
  EXPERIENCE,
  HORIZON,
  INVESTOR_TYPES,
  RISK,
  isComplete,
  isOnboarded,
} from "../profile";
import Icon from "./Icon";
import Logo from "./Logo";
import MultiChips from "./MultiChips";
import OptionCards from "./OptionCards";

const RISK_STEPS = [
  { key: "experience_level", title: "Your experience", options: EXPERIENCE },
  { key: "investment_horizon", title: "Your goal & horizon", options: HORIZON },
  { key: "risk_tolerance", title: "Risk tolerance", options: RISK },
];

const PRIMARY_BTN =
  "inline-flex items-center gap-2 rounded-xl bg-accent px-6 py-3 text-sm font-semibold text-obsidian shadow-lg shadow-accent/10 transition hover:brightness-110 disabled:cursor-not-allowed disabled:from-slate-700 disabled:to-slate-700 disabled:text-slate-400 disabled:shadow-none";

function Question({ n, title, hint, done, children }) {
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2.5">
        <span
          className={`num grid h-6 w-6 place-items-center rounded-full text-xs font-semibold ${
            done ? "bg-accent text-obsidian" : "border border-line-strong text-slate-400"
          }`}
        >
          {done ? <Icon name="check" className="h-3.5 w-3.5" /> : n}
        </span>
        <h2 className="text-sm font-semibold text-slate-200">{t(title)}</h2>
        {hint && <span className="text-xs text-slate-500">{t(hint)}</span>}
      </div>
      {children}
    </div>
  );
}

/**
 * Onboarding after the first sign-in, in 2 steps:
 *   1. The dashboard quiz (required): assets, investor type, content types -> saved in the DB as preferences.
 *   2. The risk profile for the AI Advisor and the Simulator (optional, can be set later).
 */
export default function ProfileSetup({ name, initialPreferences, initialProfile, onSave, onDone }) {
  const [step, setStep] = useState(1);
  const [prefs, setPrefs] = useState(initialPreferences);
  const [profile, setProfile] = useState(initialProfile);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const save = async (patch, next) => {
    setSaving(true);
    setError(null);
    try {
      await onSave(patch);
      next();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const answered = [prefs.interested_assets.length > 0, Boolean(prefs.investor_type), prefs.content_types.length > 0];

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-5 py-10">
        <div className="flex items-center justify-between">
          <Logo />
          <span className="num text-xs text-slate-500">{t("Step {step} of 2", { step })}</span>
        </div>

        <section className="card mt-10 p-5 sm:p-8">
          {step === 1 ? (
            <>
              <p className="text-sm text-accent">{name ? t("Welcome, {name}", { name }) : t("Welcome")} 👋</p>
              <h1 className="mt-1 text-2xl font-semibold text-white">{t("Let's build your daily dashboard")}</h1>
              <p className="mt-1 text-sm text-slate-400">{t("3 quick questions. Your answers pick what you see every day.")}</p>

              <div className="mt-7 space-y-7">
                <Question n={1} title="What crypto assets are you interested in?" hint="Pick any" done={answered[0]}>
                  <MultiChips name={t("Assets I follow")} options={ASSETS} value={prefs.interested_assets}
                    onChange={(v) => setPrefs((p) => ({ ...p, interested_assets: v }))} />
                </Question>
                <Question n={2} title="What type of investor are you?" done={answered[1]}>
                  <OptionCards name={t("Investor type")} options={INVESTOR_TYPES} value={prefs.investor_type}
                    cols="grid-cols-2 lg:grid-cols-4" onChange={(v) => setPrefs((p) => ({ ...p, investor_type: v }))} />
                </Question>
                <Question n={3} title="What kind of content would you like to see?" hint="Pick any" done={answered[2]}>
                  <MultiChips withIcons name={t("Content I want")} options={CONTENT_TYPES} value={prefs.content_types}
                    onChange={(v) => setPrefs((p) => ({ ...p, content_types: v }))} />
                </Question>
              </div>
            </>
          ) : (
            <>
              <p className="text-sm text-accent">{t("Almost done")}</p>
              <h1 className="mt-1 text-2xl font-semibold text-white">{t("Tailor your AI Advisor")}</h1>
              <p className="mt-1 text-sm text-slate-400">
                {t("Used by the AI chat and the portfolio simulator. Optional: skip it and the AI will ask when it needs it.")}
              </p>
              <div className="mt-7 space-y-7">
                {RISK_STEPS.map((s, i) => (
                  <Question key={s.key} n={i + 1} title={s.title} done={Boolean(profile[s.key])}>
                    <OptionCards name={t(s.title)} options={s.options} value={profile[s.key]}
                      onChange={(v) => setProfile((p) => ({ ...p, [s.key]: v }))} />
                  </Question>
                ))}
              </div>
            </>
          )}

          {error && (
            <p role="alert" className="mt-6 rounded-lg border border-down/30 bg-down/10 px-3 py-2 text-xs text-red-300">{error}</p>
          )}

          <div className="mt-8 flex flex-col items-center gap-3 border-t border-line pt-6 sm:flex-row sm:justify-between">
            {step === 1 ? (
              <p className="num text-xs text-slate-500">{t("{n}/3 answered", { n: answered.filter(Boolean).length })}</p>
            ) : (
              <button onClick={onDone} className="text-xs text-slate-500 underline-offset-4 hover:text-slate-300 hover:underline">
                {t("Skip for now")}
              </button>
            )}
            {step === 1 ? (
              <button disabled={!isOnboarded(prefs) || saving} onClick={() => save(prefs, () => setStep(2))} className={PRIMARY_BTN}>
                {saving ? t("Saving…") : t("Continue")} <Icon name="arrow" className="h-4 w-4 rtl:rotate-180" />
              </button>
            ) : (
              <button disabled={!isComplete(profile) || saving} onClick={() => save(profile, onDone)} className={PRIMARY_BTN}>
                {saving ? t("Saving…") : t("Open My Dashboard")} <Icon name="arrow" className="h-4 w-4 rtl:rotate-180" />
              </button>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
