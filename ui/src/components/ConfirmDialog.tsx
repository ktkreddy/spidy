import { useState, useEffect } from "react";
import type { ApprovalRequest } from "../types";

interface Props {
  request: ApprovalRequest;
  onApprove: () => void;
  onDeny: () => void;
}

export default function ConfirmDialog({ request, onApprove, onDeny }: Props) {
  const [remaining, setRemaining] = useState(
    Math.max(0, request.expires_at * 1000 - Date.now()),
  );

  useEffect(() => {
    const interval = setInterval(() => {
      const left = Math.max(0, request.expires_at * 1000 - Date.now());
      setRemaining(left);
      if (left <= 0) {
        clearInterval(interval);
      }
    }, 100);
    return () => clearInterval(interval);
  }, [request.expires_at]);

  const pct = Math.min(100, (remaining / 30000) * 100);
  const secs = Math.ceil(remaining / 1000);

  const tierColor =
    request.tier === "SAFE"
      ? "text-spidy-green"
      : request.tier === "DENY"
        ? "text-spidy-red"
        : "text-spidy-yellow";

  return (
    <div className="bg-spidy-surface border border-spidy-border rounded-lg overflow-hidden">
      {/* Countdown bar */}
      <div className="h-1 bg-spidy-bg">
        <div
          className="h-full bg-spidy-yellow transition-all duration-100"
          style={{ width: `${pct}%` }}
        />
      </div>

      <div className="p-3">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-gray-100">{request.tool}</span>
            <span className={`text-[10px] font-bold uppercase ${tierColor}`}>
              {request.tier}
            </span>
          </div>
          <span className="text-xs text-spidy-muted">{secs}s</span>
        </div>

        <pre className="text-xs text-gray-400 bg-spidy-bg rounded p-2 mb-3 overflow-x-auto max-h-32">
          {JSON.stringify(request.args, null, 2)}
        </pre>

        <div className="flex gap-2">
          <button
            onClick={onApprove}
            className="flex-1 px-3 py-1.5 bg-spidy-green/20 text-spidy-green border border-spidy-green/30 rounded text-xs font-semibold hover:bg-spidy-green/30 transition-colors"
          >
            Approve
          </button>
          <button
            onClick={onDeny}
            className="flex-1 px-3 py-1.5 bg-spidy-red/20 text-spidy-red border border-spidy-red/30 rounded text-xs font-semibold hover:bg-spidy-red/30 transition-colors"
          >
            Deny
          </button>
        </div>
      </div>
    </div>
  );
}
