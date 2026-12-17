import Icon from "../Icon";

/**
 * 👍 / 👎 for one dashboard item. value: 1, -1 or 0/undefined.
 * Clicking the active thumb again takes the vote back (sends 0).
 * size "md" (a whole card) shows a "Helpful?" prompt, then "Saved ✓" once voted, so the
 * feedback loop is obvious; size "sm" (one news row) stays compact.
 */
export default function VoteButtons({ value = 0, onVote, size = "md", label }) {
  const compact = size === "sm";
  const box = compact ? "h-7 w-7" : "h-9 w-9";
  const icon = compact ? "h-3.5 w-3.5" : "h-[18px] w-[18px]";
  const btn = (v, name, activeCls, hoverCls, title) => {
    const active = value === v;
    return (
      <button
        type="button"
        onClick={() => onVote(active ? 0 : v)}
        aria-pressed={active}
        title={active ? `${title} (click again to undo)` : title}
        aria-label={`${title}${label ? `: ${label}` : ""}`}
        className={`grid ${box} place-items-center rounded-lg border transition active:scale-95 ${
          active ? activeCls : `border-line-strong bg-white/[0.04] text-slate-300 ${hoverCls}`
        }`}
      >
        <Icon name={name} className={icon} />
      </button>
    );
  };
  return (
    <div className="flex shrink-0 items-center gap-1.5">
      {!compact && (
        <span className={`mr-1 text-xs font-medium ${value ? "text-accent" : "text-slate-400"}`} aria-live="polite">
          {value ? "Saved ✓" : "Helpful?"}
        </span>
      )}
      {btn(1, "thumbUp", "border-up/60 bg-up/20 text-up", "hover:border-up/50 hover:text-up", "Helpful")}
      {btn(-1, "thumbDown", "border-down/60 bg-down/20 text-down", "hover:border-down/50 hover:text-down", "Not for me")}
    </div>
  );
}
