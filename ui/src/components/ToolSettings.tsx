import { useState, useEffect, useCallback } from "react";
import type { SessionInfo, TierMap } from "../types";

interface Props {
  session: SessionInfo | null;
  onSessionUpdate: (s: SessionInfo) => void;
}

const TIER_ORDER = ["SAFE", "CONFIRM", "DENY"] as const;

const tierStyles: Record<string, string> = {
  SAFE: "bg-spidy-green/10 border-spidy-green/30 text-spidy-green",
  CONFIRM: "bg-spidy-yellow/10 border-spidy-yellow/30 text-spidy-yellow",
  DENY: "bg-spidy-red/10 border-spidy-red/30 text-spidy-red",
};

export default function ToolSettings({ session, onSessionUpdate }: Props) {
  const [tiers, setTiers] = useState<TierMap>({});
  const [loading, setLoading] = useState(false);

  const loadTiers = useCallback(async () => {
    try {
      const res = await fetch("/api/tools/tiers");
      const data = await res.json();
      setTiers(data);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadTiers();
  }, [loadTiers]);

  const updateTier = async (tool: string, tier: string) => {
    const newTiers = { ...tiers, [tool]: tier as "SAFE" | "CONFIRM" | "DENY" };
    setTiers(newTiers);
    await fetch("/api/tools/tiers", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [tool]: tier }),
    });
  };

  const resetTiers = async () => {
    setLoading(true);
    const res = await fetch("/api/tools/tiers/reset", { method: "POST" });
    const data = await res.json();
    setTiers(data);
    setLoading(false);
  };

  const toggleMode = async () => {
    if (!session) return;
    const newMode = session.approval_mode === "supervised" ? "standard" : "supervised";
    const res = await fetch("/api/session/mode", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: newMode }),
    });
    const data = await res.json();
    onSessionUpdate({ ...session, approval_mode: data.mode });
  };

  const toolsByTier: Record<string, string[]> = { SAFE: [], CONFIRM: [], DENY: [] };
  for (const [tool, tier] of Object.entries(tiers)) {
    if (toolsByTier[tier]) toolsByTier[tier].push(tool);
  }

  return (
    <div className="p-3 space-y-4">
      {/* Mode toggle */}
      <div className="bg-spidy-surface border border-spidy-border rounded p-3">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-xs font-semibold text-gray-300">Approval Mode</h3>
            <p className="text-[10px] text-spidy-muted mt-0.5">
              {session?.approval_mode === "supervised"
                ? "All tools require your approval before executing"
                : "Only CONFIRM-tier tools need approval"}
            </p>
          </div>
          <button
            onClick={toggleMode}
            className={`px-3 py-1.5 rounded text-xs font-semibold transition-colors ${
              session?.approval_mode === "supervised"
                ? "bg-spidy-yellow/20 text-spidy-yellow border border-spidy-yellow/30"
                : "bg-spidy-green/20 text-spidy-green border border-spidy-green/30"
            }`}
          >
            {session?.approval_mode === "supervised" ? "Supervised" : "Standard"}
          </button>
        </div>
      </div>

      {/* Tier columns */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <h3 className="text-xs font-semibold text-gray-300">Tool Safety Tiers</h3>
          <button
            onClick={resetTiers}
            disabled={loading}
            className="text-[10px] text-spidy-muted hover:text-gray-300 transition-colors"
          >
            Reset to defaults
          </button>
        </div>

        <div className="grid grid-cols-3 gap-2">
          {TIER_ORDER.map((tier) => (
            <div key={tier} className="space-y-1">
              <div
                className={`text-center text-[10px] font-bold uppercase py-1 rounded border ${tierStyles[tier]}`}
              >
                {tier}
              </div>
              {toolsByTier[tier].map((tool) => (
                <div
                  key={tool}
                  className="bg-spidy-surface border border-spidy-border rounded px-2 py-1.5 text-[10px] text-gray-300 flex items-center justify-between group"
                >
                  <span className="truncate">{tool}</span>
                  <select
                    value={tier}
                    onChange={(e) => updateTier(tool, e.target.value)}
                    className="bg-spidy-bg text-[9px] border border-spidy-border rounded px-1 py-0.5 opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer"
                  >
                    {TIER_ORDER.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
