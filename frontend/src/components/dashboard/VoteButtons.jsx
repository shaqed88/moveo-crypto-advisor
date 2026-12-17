import Icon from "../Icon";

/**
 * 👍 / 👎 for one dashboard item. value: 1, -1 or 0/undefined.
 * Clicking the active thumb again takes the vote back (sends 0).
 */
export default function VoteButtons({ value = 0, onVote, size = "md", label }) {
  const box = size === "sm" ? "h-7 w-7" : "h-8 w-8";
  const icon = size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4";
  const btn = (v, name, activeCls, title) => {
    const active = value === v;
    return (
      <button
        type="button"
        onClick={() => onVote(active ? 0 : v)}
        aria-pressed={active}
        title={title}
        aria-label={`${title}${label ? `: ${label}` : ""}`}
        className={`grid ${box} place-items-center rounded-lg border transition ${
          active ? activeCls : "border-line text-slate-500 hover:border-line-strong hover:text-slate-200"
        }`}
      >
        <Icon name={name} className={icon} />
      </button>
    );
  };
  return (
    <div className="flex items-center gap-1.5">
      {btn(1, "thumbUp", "border-up/50 bg-up/15 text-up", "Helpful")}
      {btn(-1, "thumbDown", "border-down/50 bg-down/15 text-down", "Not for me")}
    </div>
  );
}
