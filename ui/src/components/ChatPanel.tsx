import { useState, useRef, useEffect } from "react";
import type { ChatMessage } from "../types";

interface Props {
  messages: ChatMessage[];
  onSend: (text: string) => void;
  waiting: boolean;
  listening: boolean;
  pendingApprovals: number;
}

export default function ChatPanel({ messages, onSend, waiting, listening, pendingApprovals }: Props) {
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, waiting]);

  const submit = () => {
    const text = input.trim();
    if (!text) return;
    onSend(text);
    setInput("");
  };

  return (
    <div className="flex flex-col h-full">
      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {messages.length === 0 && !listening && (
          <div className="flex items-center justify-center h-full text-spidy-muted text-sm">
            <div className="text-center">
              <p className="text-2xl mb-2">🕷️</p>
              <p>Say "Hey Spidy" or type a message</p>
            </div>
          </div>
        )}
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[80%] px-3 py-2 rounded-lg text-sm whitespace-pre-wrap ${
                msg.role === "user"
                  ? "bg-spidy-accent text-white"
                  : "bg-spidy-surface border border-spidy-border text-gray-200"
              }`}
            >
              {msg.content}
            </div>
          </div>
        ))}

        {listening && (
          <div className="flex justify-center my-2">
            <div className="flex items-center gap-2 bg-spidy-accent/10 border border-spidy-accent/30 rounded-full px-4 py-2 text-sm">
              <span className="relative flex h-3 w-3">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-spidy-red opacity-75"></span>
                <span className="relative inline-flex rounded-full h-3 w-3 bg-spidy-red"></span>
              </span>
              <span className="text-spidy-accent font-medium">Listening...</span>
            </div>
          </div>
        )}

        {waiting && (
          <div className="flex justify-start">
            <div className="bg-spidy-surface border border-spidy-border rounded-lg px-4 py-2 text-sm">
              {pendingApprovals > 0 ? (
                <span className="text-spidy-yellow animate-pulse-glow">
                  Waiting for approval...
                </span>
              ) : (
                <span className="text-spidy-muted animate-pulse">
                  Thinking...
                </span>
              )}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      {/* Input */}
      <div className="border-t border-spidy-border p-3">
        <div className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit()}
            placeholder='Type a message... (or say "Hey Spidy")'
            className="flex-1 bg-spidy-bg border border-spidy-border rounded-lg px-3 py-2 text-sm text-gray-100 placeholder-spidy-muted focus:outline-none focus:border-spidy-accent"
          />
          <button
            onClick={submit}
            disabled={!input.trim()}
            className="px-4 py-2 bg-spidy-accent text-white rounded-lg text-sm font-medium hover:bg-indigo-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            Send
          </button>
        </div>
      </div>
    </div>
  );
}
