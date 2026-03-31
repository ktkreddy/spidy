import { useState, useEffect, useCallback } from "react";
import type { AuditEntry } from "../types";

const verdictColors: Record<string, string> = {
  EXECUTED: "text-spidy-green",
  DENIED: "text-spidy-red",
  USER_DENIED: "text-spidy-red",
  RATE_LIMITED: "text-spidy-yellow",
  DRY_RUN: "text-spidy-muted",
  EXEC_ERROR: "text-spidy-red",
};

export default function AuditLog() {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [offset, setOffset] = useState(0);
  const limit = 50;

  const load = useCallback(async (off: number) => {
    setLoading(true);
    try {
      const res = await fetch(`/api/audit?limit=${limit}&offset=${off}`);
      const data = await res.json();
      setEntries(data);
      setOffset(off);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(0);
  }, [load]);

  const formatTime = (ts: number) =>
    new Date(ts * 1000).toLocaleString("en-US", {
      hour12: false,
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });

  return (
    <div className="p-3">
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs text-spidy-muted">
          Showing {entries.length} entries (offset {offset})
        </span>
        <div className="flex gap-1">
          <button
            onClick={() => load(Math.max(0, offset - limit))}
            disabled={offset === 0}
            className="px-2 py-1 text-[10px] bg-spidy-surface border border-spidy-border rounded disabled:opacity-30"
          >
            Prev
          </button>
          <button
            onClick={() => load(offset + limit)}
            disabled={entries.length < limit}
            className="px-2 py-1 text-[10px] bg-spidy-surface border border-spidy-border rounded disabled:opacity-30"
          >
            Next
          </button>
        </div>
      </div>

      {loading && <p className="text-xs text-spidy-muted">Loading...</p>}

      <div className="space-y-1">
        {entries.map((e) => {
          const color = verdictColors[e.verdict.split(":")[0]] || "text-gray-300";
          return (
            <div
              key={e.id}
              className="bg-spidy-surface border border-spidy-border rounded p-2 text-xs"
            >
              <div className="flex items-center gap-2 mb-1">
                <span className="font-medium text-gray-200">{e.tool_name}</span>
                <span className={`font-semibold ${color}`}>{e.verdict}</span>
                <span className="text-spidy-muted ml-auto">{formatTime(e.ts)}</span>
              </div>
              <div className="flex gap-3 text-[10px] text-spidy-muted">
                <span>Tier: {e.safety_tier}</span>
                {e.latency_ms > 0 && <span>{e.latency_ms.toFixed(0)}ms</span>}
                {e.user_confirmed != null && (
                  <span>
                    User: {e.user_confirmed ? "approved" : "denied"}
                  </span>
                )}
                <span className="font-mono">{e.session_id}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
