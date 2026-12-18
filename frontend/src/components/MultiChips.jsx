import Icon from "./Icon";
import { t } from "../i18n.jsx";

/** Multi-select chip group (onboarding + profile drawer). value = array of selected option values. */
export default function MultiChips({ options, value = [], onChange, name, withIcons = false }) {
  const toggle = (v) => onChange(value.includes(v) ? value.filter((x) => x !== v) : [...value, v]);
  return (
    <div role="group" aria-label={name} className="flex flex-wrap gap-2">
      {options.map((o) => {
        const active = value.includes(o.value);
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={active}
            onClick={() => toggle(o.value)}
            className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-start text-sm transition ${
              active
                ? "border-accent/70 bg-accent/10 text-white shadow-[0_0_0_1px_rgb(34_211_238/0.25)]"
                : "border-line bg-surface text-slate-300 hover:border-line-strong hover:text-white"
            }`}
          >
            {withIcons && o.icon && <Icon name={o.icon} className={`h-4 w-4 ${active ? "text-accent" : "text-slate-500"}`} />}
            <span>
              <span className="font-semibold">{t(o.label)}</span>
              {o.hint && <span className={`ms-1.5 text-xs ${active ? "text-slate-300" : "text-slate-500"}`}>{t(o.hint)}</span>}
            </span>
            {active && <Icon name="check" className="h-3.5 w-3.5 text-accent" />}
          </button>
        );
      })}
    </div>
  );
}
