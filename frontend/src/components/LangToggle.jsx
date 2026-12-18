import { useId } from "react";
import { useLang } from "../i18n.jsx";

// Small SVG flags: Windows shows flag emojis as two letters, so they are drawn here
function UK() {
  const clip = useId();
  return (
    <svg viewBox="0 0 60 30" className="h-3 w-[18px] shrink-0 rounded-[2px]" aria-hidden="true">
      <clipPath id={clip}><path d="M30,15 h30 v15 z v15 h-30 z h-30 v-15 z v-15 h30 z" /></clipPath>
      <path d="M0,0 v30 h60 v-30 z" fill="#012169" />
      <path d="M0,0 L60,30 M60,0 L0,30" stroke="#fff" strokeWidth="6" />
      <path d="M0,0 L60,30 M60,0 L0,30" clipPath={`url(#${clip})`} stroke="#C8102E" strokeWidth="4" />
      <path d="M30,0 v30 M0,15 h60" stroke="#fff" strokeWidth="10" />
      <path d="M30,0 v30 M0,15 h60" stroke="#C8102E" strokeWidth="6" />
    </svg>
  );
}
const IL = () => (
  <svg viewBox="0 0 22 16" className="h-3 w-[17px] shrink-0 rounded-[2px]" aria-hidden="true">
    <rect width="22" height="16" fill="#fff" />
    <rect y="1.5" width="22" height="2.2" fill="#0038b8" />
    <rect y="12.3" width="22" height="2.2" fill="#0038b8" />
    <path d="M11 4.9 L13.7 9.5 H8.3 Z M11 11.1 L8.3 6.5 H13.7 Z" fill="none" stroke="#0038b8" strokeWidth="0.8" />
  </svg>
);

const OPTIONS = [
  ["en", UK, "EN", "English"],
  ["he", IL, "עב", "עברית"],
];

/**
 * EN / עב switch: two equal halves and one highlight that slides between them.
 * Always EN on the left, so it does not jump when the page flips to right-to-left.
 */
export default function LangToggle({ className = "" }) {
  const { lang, setLang } = useLang();
  return (
    <div
      role="radiogroup"
      aria-label="Language / שפה"
      dir="ltr"
      className={`relative grid h-8 w-[76px] shrink-0 sm:w-[104px] grid-cols-2 rounded-full border border-line-strong bg-surface-2 p-0.5 ${className}`}
    >
      <span
        aria-hidden="true"
        className={`absolute inset-y-0.5 start-0.5 w-[calc(50%-2px)] rounded-full bg-white/10 ring-1 ring-accent/60 transition-transform duration-300 ease-out motion-reduce:transition-none ${
          lang === "he" ? "translate-x-full" : ""
        }`}
      />
      {OPTIONS.map(([value, Flag, label, name]) => {
        const on = lang === value;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={on}
            aria-label={name}
            lang={value}
            onClick={() => setLang(value)}
            className={`relative z-10 inline-flex items-center justify-center gap-1.5 rounded-full text-xs font-semibold transition-colors duration-300 ${
              on ? "text-white" : "text-slate-500 hover:text-slate-300"
            }`}
          >
            <span className={`transition-opacity duration-300 max-sm:hidden ${on ? "" : "opacity-50"}`}><Flag /></span>
            {label}
          </button>
        );
      })}
    </div>
  );
}
