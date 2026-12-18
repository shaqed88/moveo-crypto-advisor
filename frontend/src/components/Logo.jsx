import { t } from "../i18n.jsx";

/** compact: no tagline. narrow: icon only on phones, where the header needs the room. */
export default function Logo({ compact = false, narrow = false }) {
  return (
    <div className="flex items-center gap-2.5" dir="ltr">
      <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent shadow-lg shadow-accent/10">
        <svg viewBox="0 0 24 24" className="h-4.5 w-4.5 text-obsidian" fill="none" stroke="currentColor" strokeWidth="2.4"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M4 16l5-5 3 3 7-7M15 7h4v4" />
        </svg>
      </div>
      <div className={`leading-tight ${narrow ? "max-sm:hidden" : ""}`}>
        <div className="text-sm font-semibold tracking-tight text-white">
          CryptoAdvisor <span className="text-accent">AI</span>
        </div>
        {!compact && <div className="hidden text-[11px] text-slate-500 sm:block">{t("Live data · Personal guidance")}</div>}
      </div>
    </div>
  );
}
