const TONE = {
  up: "border-up/30 text-up",
  down: "border-down/30 text-red-300",
  warn: "border-amber-400/30 text-amber-300",
  accent: "border-accent/30 text-accent",
  muted: "border-line text-slate-400",
};
const DOT = { up: "bg-up", down: "bg-down", warn: "bg-amber-400", accent: "bg-accent", muted: "bg-slate-500" };
export const SENTIMENT_TONE = { Bullish: "up", Bearish: "down", Neutral: "muted" };

/** A small signal tag: square corners, one line, colour only where it carries meaning. */
export default function Tag({ tone = "muted", dot = false, className = "", children, ...props }) {
  return (
    <span {...props} className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded border px-1.5 py-0.5 font-mono text-[10px] leading-none ${TONE[tone]} ${className}`}>
      {dot && <span aria-hidden="true" className={`h-1 w-1 rounded-full ${DOT[tone]}`} />}
      {children}
    </span>
  );
}
