import { useState } from "react";

function Pill({ tool }) {
  const running = tool.status === "running";
  const failed = tool.status === "failed";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] ${
        running
          ? "border-accent/40 bg-accent/10 text-accent"
          : failed
            ? "border-down/30 bg-down/10 text-down"
            : "border-line bg-surface-2 text-slate-300"
      }`}
    >
      {running ? (
        <span className="h-2.5 w-2.5 animate-spin rounded-full border-[1.5px] border-accent border-t-transparent" />
      ) : failed ? (
        <span>!</span>
      ) : (
        <span className="text-up">✓</span>
      )}
      {running ? `${tool.label}…` : tool.summary || tool.label}
    </span>
  );
}

/** Agent steps: open while working, collapsible once the answer is done. */
export default function ToolPills({ tools, streaming }) {
  const [open, setOpen] = useState(true);
  if (!tools.length) return null;
  const expanded = streaming || open;
  const done = tools.filter((t) => t.status !== "running").length;

  return (
    <div className="mb-3">
      <button
        onClick={() => setOpen((o) => !o)}
        disabled={streaming}
        className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-500 hover:text-slate-300 disabled:hover:text-slate-500"
      >
        <span className={`transition-transform ${expanded ? "rotate-90" : ""}`}>▸</span>
        Agent steps · {done}/{tools.length}
      </button>
      {expanded && (
        <div className="flex flex-wrap gap-1.5">
          {tools.map((t) => (
            <Pill key={t.id} tool={t} />
          ))}
        </div>
      )}
    </div>
  );
}
