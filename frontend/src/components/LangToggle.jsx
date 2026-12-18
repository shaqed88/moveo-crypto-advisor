import { useLang } from "../i18n.jsx";

// Small SVG flags: Windows shows flag emojis as two letters, so they are drawn here
const UK = (
  <svg viewBox="0 0 60 30" className="h-3 w-[18px] rounded-[2px]" aria-hidden="true">
    <clipPath id="uk-c"><path d="M30,15 h30 v15 z v15 h-30 z h-30 v-15 z v-15 h30 z" /></clipPath>
    <path d="M0,0 v30 h60 v-30 z" fill="#012169" />
    <path d="M0,0 L60,30 M60,0 L0,30" stroke="#fff" strokeWidth="6" />
    <path d="M0,0 L60,30 M60,0 L0,30" clipPath="url(#uk-c)" stroke="#C8102E" strokeWidth="4" />
    <path d="M30,0 v30 M0,15 h60" stroke="#fff" strokeWidth="10" />
    <path d="M30,0 v30 M0,15 h60" stroke="#C8102E" strokeWidth="6" />
  </svg>
);
const IL = (
  <svg viewBox="0 0 22 16" className="h-3 w-[17px] rounded-[2px]" aria-hidden="true">
    <rect width="22" height="16" fill="#fff" />
    <rect y="1.5" width="22" height="2.2" fill="#0038b8" />
    <rect y="12.3" width="22" height="2.2" fill="#0038b8" />
    <path d="M11 4.9 L13.7 9.5 H8.3 Z M11 11.1 L8.3 6.5 H13.7 Z" fill="none" stroke="#0038b8" strokeWidth="0.8" />
  </svg>
);

/** EN / עב switch. The whole interface changes language and direction (RTL for Hebrew). */
export default function LangToggle({ className = "" }) {
  const { lang, setLang } = useLang();
  const opt = (value, flag, label, name) => (
    <button
      type="button"
      onClick={() => setLang(value)}
      aria-pressed={lang === value}
      lang={value}
      title={name}
      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-1 text-xs font-semibold transition-colors ${
        lang === value ? "bg-accent text-obsidian" : "text-slate-400 hover:text-white"
      }`}
    >
      <span className="max-sm:hidden">{flag}</span>
      {label}
    </button>
  );
  return (
    <div role="group" aria-label="Language / שפה" dir="ltr" className={`flex shrink-0 items-center rounded-full border border-line-strong bg-surface p-0.5 ${className}`}>
      {opt("en", UK, "EN", "English")}
      {opt("he", IL, "עב", "עברית")}
    </div>
  );
}
