import Icon from "./Icon";
import { t } from "../i18n.jsx";

/** Clickable card group used by onboarding and the profile drawer. */
export default function OptionCards({ options, value, onChange, compact = false, name, cols }) {
  return (
    <div role="radiogroup" aria-label={name} className={`grid gap-2.5 ${cols || (compact ? "grid-cols-3" : "sm:grid-cols-3")}`}>
      {options.map((o) => {
        const active = value === o.value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={`group relative rounded-xl border text-start transition ${compact ? "p-3" : "p-4"} ${
              active
                ? "border-accent/70 bg-accent/10 shadow-[0_0_0_1px_rgb(34_211_238/0.25)]"
                : "border-line bg-surface hover:border-line-strong hover:bg-white/[0.02]"
            }`}
          >
            {active && (
              <span className="absolute top-2.5 end-2.5 grid h-5 w-5 place-items-center rounded-full bg-accent text-obsidian">
                <Icon name="check" className="h-3 w-3" />
              </span>
            )}
            {o.icon && (
              <span
                className={`mb-2.5 grid place-items-center rounded-lg ${compact ? "h-8 w-8" : "h-10 w-10"} ${
                  active ? "bg-accent/20 text-accent" : "bg-white/5 text-slate-400 group-hover:text-slate-200"
                }`}
              >
                <Icon name={o.icon} className={compact ? "h-4 w-4" : "h-5 w-5"} />
              </span>
            )}
            <span className={`block font-semibold text-white ${compact ? "text-sm" : ""}`}>
              {t(o.label)}
              {o.sub && !compact && <span className="font-normal text-slate-400"> · {t(o.sub)}</span>}
            </span>
            <span className={`mt-0.5 block text-slate-500 ${compact ? "text-[11px]" : "text-xs"}`}>{t(o.hint)}</span>
          </button>
        );
      })}
    </div>
  );
}
