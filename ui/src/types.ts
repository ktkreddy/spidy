export interface SpidyEvent {
  type: string;
  ts: number;
  data: Record<string, unknown>;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  ts: number;
}

export interface ApprovalRequest {
  tool: string;
  args: Record<string, unknown>;
  tier: string;
  expires_at: number;
}

export interface AuditEntry {
  id: number;
  ts: number;
  tool_name: string;
  arguments: string;
  safety_tier: string;
  verdict: string;
  user_confirmed: number | null;
  result_preview: string;
  latency_ms: number;
  session_id: string;
}

export interface MemoryFact {
  id: number;
  text: string;
  created_at?: number;
  rank?: number;
}

export interface SessionInfo {
  session_id: string;
  turn_count: number;
  memory_turns: number;
  approval_mode: string;
  uptime_s: number;
  model: string;
  wake_word_enabled?: boolean;
}

export type TierMap = Record<string, "SAFE" | "CONFIRM" | "DENY">;

export interface ActivityItem {
  id: string;
  type: string;
  ts: number;
  data: Record<string, unknown>;
}
