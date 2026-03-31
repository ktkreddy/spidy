import type { ActivityItem } from "../types";

interface Props {
  items: ActivityItem[];
}

const typeIcons: Record<string, string> = {
  tool_call: "🔧",
  tool_result: "📦",
  guardian_decision: "🛡️",
  confirm_request: "⏳",
  confirm_response: "✅",
  error: "❌",
  checkpoint_saved: "💾",
  memory_recall: "🧠",
  tts_start: "🔊",
  tts_done: "🔇",
};

const verdictColors: Record<string, string> = {
  EXECUTING: "text-spidy-green",
  DENIED: "text-spidy-red",
  BLOCKED: "text-spidy-red",
  AWAITING_APPROVAL: "text-spidy-yellow",
  USER_DENIED: "text-spidy-red",
  RATE_LIMITED: "text-spidy-yellow",
};

function formatTime(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString("en-US", {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function renderDetail(item: ActivityItem): string {
  const d = item.data;
  switch (item.type) {
    case "tool_call":
      return `${d.tool} [${d.tier}]`;
    case "tool_result":
      return `${d.tool} — ${d.latency_ms}ms (${d.result_chars} chars)`;
    case "guardian_decision":
      return `${d.tool}: ${d.verdict}`;
    case "confirm_request":
      return `${d.tool} — awaiting approval`;
    case "confirm_response":
      return `${d.tool}: ${d.approved ? "APPROVED" : "DENIED"}`;
    case "error":
      return String(d.message || "Unknown error");
    case "checkpoint_saved":
      return `Turn ${d.turn}`;
    case "memory_recall": {
      const facts = d.facts as string[];
      return facts ? `${facts.length} fact(s) recalled` : "";
    }
    default:
      return "";
  }
}

export default function ActivityFeed({ items }: Props) {
  if (items.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-spidy-muted text-sm p-8">
        <div className="text-center">
          <p className="text-xl mb-2">📡</p>
          <p>No activity yet</p>
        </div>
      </div>
    );
  }

  return (
    <div className="divide-y divide-spidy-border">
      {items.map((item) => {
        const verdict = item.data.verdict as string | undefined;
        const verdictColor = verdict
          ? verdictColors[verdict.split(":")[0]] || "text-gray-300"
          : "";

        return (
          <div key={item.id} className="px-3 py-2 hover:bg-spidy-bg/50 transition-colors">
            <div className="flex items-start gap-2 text-xs">
              <span className="flex-shrink-0 mt-0.5">{typeIcons[item.type] || "•"}</span>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-gray-300">{item.type}</span>
                  <span className="text-spidy-muted">{formatTime(item.ts)}</span>
                  {item.data.latency_ms != null && (
                    <span className="text-spidy-accent text-[10px] font-mono">
                      {(item.data.latency_ms as number).toFixed(0)}ms
                    </span>
                  )}
                </div>
                <p className={`text-gray-400 truncate ${verdictColor}`}>
                  {renderDetail(item)}
                </p>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
