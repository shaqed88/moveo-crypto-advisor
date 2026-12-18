import { t } from "../i18n.jsx";
import { useState } from "react";
import Icon from "./Icon";

// The server's step label -> a short name and an icon. Unknown labels are shown as they are.
const STEPS = {
  "Fetching live prices": ["Checking CoinGecko", "chart"],
  "Fetching top coins by market cap": ["Scanning the top coins", "chart"],
  "Fetching trending coins": ["Finding trending coins", "flame"],
  "Reading recent news": ["Reading the news feeds", "news"],
  "Fact-checking across 5 news feeds": ["Cross-checking news feeds", "shield"],
  "Checking the Fear & Greed Index": ["Reading Fear & Greed", "activity"],
  "Calculating your allocation": ["Calculating the allocation", "pie"],
  "Updating your risk profile": ["Updating your profile", "user"],
  "Running the risk engine on 180 days of prices": ["Running quant.py · risk", "pulse"],
  "Backtesting DCA vs. lump sum": ["Running quant.py · backtest", "clock"],
  "Stress-testing the portfolio": ["Running quant.py · stress", "scale"],
};
const DOT = { running: "live-dot bg-accent", failed: "bg-down", done: "bg-up" };
const STATE = { running: "running", failed: "failed", done: "done" };

function Step({ tool, last }) {
  const [label, icon] = STEPS[tool.label] || [tool.label, "spark"];
  const status = STATE[tool.status] || "done";
  return (
    <li className="relative flex min-w-0 items-center gap-2.5 py-1 ps-5">
      {!last && <span aria-hidden="true" className="absolute start-[3px] top-1/2 h-full w-px bg-line-strong" />}
      <span aria-hidden="true" className={`absolute start-0 h-[7px] w-[7px] rounded-full ring-4 ring-obsidian ${DOT[status]}`} />
      <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-md border px-2 py-1 text-xs ${
        status === "running" ? "border-accent/40 text-white" : status === "failed" ? "border-down/40 text-red-300" : "border-line text-slate-300"}`}>
        <Icon name={icon} className={`h-3.5 w-3.5 ${status === "running" ? "text-accent" : "text-slate-500"}`} />
        {t(label)}
      </span>
      <span className="min-w-0 truncate font-mono text-[11px] text-slate-500" title={tool.summary} dir="auto">
        {status === "running" ? t("running") : tool.summary || t(status)}
      </span>
    </li>
  );
}

/** What the agent did, as a timeline: open while it works, collapsible once the answer is done. */
export default function ToolPills({ tools, streaming }) {
  const [open, setOpen] = useState(true);
  if (!tools.length) return null;
  const expanded = streaming || open;
  const failed = tools.filter((t) => t.status === "failed").length;
  const done = tools.filter((x) => x.status !== "running").length;

  return (
    <div className="mb-4" dir="ltr">
      <button
        onClick={() => setOpen((o) => !o)}
        disabled={streaming}
        aria-expanded={expanded}
        className="flex items-center gap-1.5 text-xs text-slate-500 transition-colors enabled:hover:text-slate-200"
      >
        <span aria-hidden="true" className={`transition-transform ${expanded ? "rotate-90" : ""}`}>▸</span>
        {streaming && done < tools.length
          ? t("Working, step {n}", { n: done + 1 })
          : `${tools.length === 1 ? t("1 step") : t("{n} steps", { n: tools.length })}${failed ? `, ${t("{n} failed", { n: failed })}` : ""}`}
      </button>
      {expanded && (
        <ol className="mt-1.5">
          {tools.map((t, i) => <Step key={t.id} tool={t} last={i === tools.length - 1} />)}
        </ol>
      )}
    </div>
  );
}
