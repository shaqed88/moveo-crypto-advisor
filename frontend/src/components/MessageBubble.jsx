import TracePanel from "./TracePanel";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import AllocationCard from "./AllocationCard";
import Icon from "./Icon";
import NewsChips from "./NewsChips";
import { BacktestWidget } from "./quant/BacktestChart";
import { RiskWidget } from "./quant/RiskMetrics";
import { StressWidget } from "./quant/StressTest";
import ToolPills from "./ToolPills";

const mdComponents = {
  // Wide tables scroll horizontally instead of breaking the layout
  table: ({ node, ...props }) => (
    <div className="table-wrap">
      <table {...props} />
    </div>
  ),
  a: ({ node, ...props }) => <a target="_blank" rel="noreferrer" {...props} />,
};

export default function MessageBubble({ message, showFollowups = false, onFollowup }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div dir="auto" className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md border border-line bg-surface px-4 py-2.5 text-[15px] text-slate-100">
          {message.text}
        </div>
      </div>
    );
  }

  const waiting = message.streaming && !message.text && message.tools.length === 0;

  return (
    <div className="flex gap-3">
      <div className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-accent to-accent-2 text-obsidian">
        <Icon name="spark" className="h-4 w-4" />
      </div>
      <div className="min-w-0 flex-1">
        <ToolPills tools={message.tools} streaming={message.streaming} />
        {message.allocation && <AllocationCard allocation={message.allocation} />}
        {message.risk && <RiskWidget risk={message.risk} />}
        {message.backtest && <BacktestWidget backtest={message.backtest} />}
        {message.stress && <StressWidget stress={message.stress} />}
        {waiting && <div className="caret text-sm text-slate-500">Thinking</div>}
        {message.text && (
          <div dir="auto" className={`prose-chat ${message.streaming ? "caret" : ""}`}>
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={mdComponents}>
              {message.text}
            </ReactMarkdown>
          </div>
        )}
        <NewsChips articles={message.news} />
        {!message.streaming && <TracePanel trace={message.trace} />}
        {showFollowups && message.followups?.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2" aria-label="Suggested follow-ups">
            {message.followups.map((f) => (
              <button
                key={f}
                dir="auto"
                onClick={() => onFollowup(f)}
                className="inline-flex items-center gap-1.5 rounded-full border border-accent/30 bg-accent/[0.06] px-3 py-1.5 text-xs text-slate-200 transition hover:border-accent/60 hover:bg-accent/15 hover:text-white"
              >
                <Icon name="arrow" className="h-3 w-3 text-accent" />
                {f}
              </button>
            ))}
          </div>
        )}
        {message.error && (
          <div className="mt-2 rounded-lg border border-down/30 bg-down/10 px-3 py-2 text-sm text-red-300">{message.error}</div>
        )}
      </div>
    </div>
  );
}
