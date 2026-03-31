import { useState, useEffect, useCallback, useRef } from "react";
import { useWebSocket } from "./hooks/useWebSocket";
import type {
  ChatMessage,
  SpidyEvent,
  ApprovalRequest,
  ActivityItem,
  SessionInfo,
} from "./types";
import StatusBar from "./components/StatusBar";
import ChatPanel from "./components/ChatPanel";
import ApprovalQueue from "./components/ApprovalQueue";
import ActivityFeed from "./components/ActivityFeed";
import MemoryViewer from "./components/MemoryViewer";
import AuditLog from "./components/AuditLog";
import MetricsDashboard from "./components/MetricsDashboard";
import ToolSettings from "./components/ToolSettings";

type Tab = "approvals" | "activity" | "memory" | "audit" | "metrics" | "settings";

let eventIdCounter = 0;

export default function App() {
  const { connected, send, addListener } = useWebSocket();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pendingApprovals, setPendingApprovals] = useState<ApprovalRequest[]>([]);
  const [activityItems, setActivityItems] = useState<ActivityItem[]>([]);
  const [activeTab, setActiveTab] = useState<Tab>("approvals");
  const [waiting, setWaiting] = useState(false);
  const [listening, setListening] = useState(false);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [latencies, setLatencies] = useState<{ step: string; ms: number; ts: number }[]>([]);
  const metricsRef = useRef(latencies);
  metricsRef.current = latencies;

  useEffect(() => {
    fetch("/api/session")
      .then((r) => r.json())
      .then(setSession)
      .catch(() => {});
  }, []);

  const addActivity = useCallback((event: SpidyEvent) => {
    const item: ActivityItem = {
      id: `ev-${++eventIdCounter}`,
      type: event.type,
      ts: event.ts,
      data: event.data,
    };
    setActivityItems((prev) => [item, ...prev].slice(0, 200));
  }, []);

  useEffect(() => {
    return addListener((event: SpidyEvent) => {
      const { type, data } = event;

      switch (type) {
        case "stt_done":
          if (data.source === "ui") break;
          setMessages((prev) => [
            ...prev,
            {
              id: `msg-${Date.now()}`,
              role: "user",
              content: data.text as string,
              ts: event.ts,
            },
          ]);
          break;

        case "llm_start":
          setWaiting(true);
          break;

        case "llm_done":
          setWaiting(false);
          if (data.answer) {
            setMessages((prev) => [
              ...prev,
              {
                id: `msg-${Date.now()}`,
                role: "assistant",
                content: data.answer as string,
                ts: event.ts,
              },
            ]);
          }
          setLatencies((prev) => [
            ...prev,
            { step: "LLM", ms: data.latency_ms as number, ts: event.ts },
          ]);
          setSession((s) => s ? { ...s, turn_count: (data.turn as number) || s.turn_count } : s);
          break;

        case "confirm_request":
          setPendingApprovals((prev) => [...prev, data as unknown as ApprovalRequest]);
          setActiveTab("approvals");
          break;

        case "confirm_response":
          setPendingApprovals((prev) =>
            prev.filter((a) => a.tool !== (data.tool as string)),
          );
          break;

        case "tool_result":
          setLatencies((prev) => [
            ...prev,
            { step: data.tool as string, ms: data.latency_ms as number, ts: event.ts },
          ]);
          break;

        case "wake_word_detected":
          setListening(true);
          break;

        case "wake_word_recording_done":
          setListening(false);
          break;

        case "mode_changed":
          setSession((s) => s ? { ...s, approval_mode: data.mode as string } : s);
          break;
      }

      if (["tool_call", "tool_result", "guardian_decision", "confirm_request",
           "confirm_response", "error", "checkpoint_saved", "memory_recall",
           "tts_start", "tts_done", "wake_word_detected", "wake_word_recording_done"].includes(type)) {
        addActivity(event);
      }
    });
  }, [addListener, addActivity]);

  const handleSend = useCallback(
    (text: string) => {
      setMessages((prev) => [
        ...prev,
        { id: `msg-${Date.now()}`, role: "user", content: text, ts: Date.now() / 1000 },
      ]);
      send({ type: "user_message", text });
    },
    [send],
  );

  const handleApprove = useCallback(
    (approved: boolean) => {
      send({ type: "confirm_response", approved });
    },
    [send],
  );

  const tabs: { key: Tab; label: string; badge?: number }[] = [
    { key: "approvals", label: "Approvals", badge: pendingApprovals.length },
    { key: "activity", label: "Activity" },
    { key: "memory", label: "Memory" },
    { key: "audit", label: "Audit" },
    { key: "metrics", label: "Metrics" },
    { key: "settings", label: "Settings" },
  ];

  return (
    <div className="flex flex-col h-screen">
      <StatusBar connected={connected} session={session} />

      <div className="flex flex-1 overflow-hidden">
        {/* Left: Chat */}
        <div className="w-[60%] border-r border-spidy-border flex flex-col">
          <ChatPanel
            messages={messages}
            onSend={handleSend}
            waiting={waiting}
            listening={listening}
            pendingApprovals={pendingApprovals.length}
          />
        </div>

        {/* Right: Dashboard */}
        <div className="w-[40%] flex flex-col">
          {/* Tabs */}
          <div className="flex border-b border-spidy-border bg-spidy-surface">
            {tabs.map((tab) => (
              <button
                key={tab.key}
                onClick={() => setActiveTab(tab.key)}
                className={`px-3 py-2 text-xs font-medium transition-colors relative ${
                  activeTab === tab.key
                    ? "text-spidy-accent border-b-2 border-spidy-accent"
                    : "text-spidy-muted hover:text-gray-300"
                }`}
              >
                {tab.label}
                {tab.badge ? (
                  <span className="ml-1.5 inline-flex items-center justify-center w-4 h-4 text-[10px] font-bold bg-spidy-red text-white rounded-full">
                    {tab.badge}
                  </span>
                ) : null}
              </button>
            ))}
          </div>

          {/* Tab content */}
          <div className="flex-1 overflow-y-auto">
            {activeTab === "approvals" && (
              <ApprovalQueue
                approvals={pendingApprovals}
                onRespond={handleApprove}
              />
            )}
            {activeTab === "activity" && <ActivityFeed items={activityItems} />}
            {activeTab === "memory" && <MemoryViewer />}
            {activeTab === "audit" && <AuditLog />}
            {activeTab === "metrics" && <MetricsDashboard latencies={latencies} />}
            {activeTab === "settings" && (
              <ToolSettings session={session} onSessionUpdate={setSession} />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
