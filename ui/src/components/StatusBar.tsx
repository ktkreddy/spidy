import type { SessionInfo } from "../types";

interface Props {
  connected: boolean;
  session: SessionInfo | null;
}

export default function StatusBar({ connected, session }: Props) {
  return (
    <header className="flex items-center justify-between px-4 py-2 bg-spidy-surface border-b border-spidy-border">
      <div className="flex items-center gap-3">
        <span className="text-lg font-bold tracking-tight">Spidy</span>
        <span className="text-xs text-spidy-muted">v2</span>
      </div>

      <div className="flex items-center gap-4 text-xs">
        {session && (
          <>
            <span className="text-spidy-muted">
              Model: <span className="text-gray-300">{session.model}</span>
            </span>
            <span className="text-spidy-muted">
              Session: <span className="text-gray-300 font-mono">{session.session_id}</span>
            </span>
            <span className="text-spidy-muted">
              Turns: <span className="text-gray-300">{session.turn_count}</span>
            </span>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase ${
                session.approval_mode === "supervised"
                  ? "bg-spidy-yellow/20 text-spidy-yellow"
                  : "bg-spidy-green/20 text-spidy-green"
              }`}
            >
              {session.approval_mode}
            </span>
            {session.wake_word_enabled && (
              <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-spidy-accent/20 text-spidy-accent">
                Wake Word
              </span>
            )}
          </>
        )}
        <span className="flex items-center gap-1.5">
          <span
            className={`w-2 h-2 rounded-full ${
              connected ? "bg-spidy-green" : "bg-spidy-red"
            }`}
          />
          <span className="text-spidy-muted">
            {connected ? "Connected" : "Disconnected"}
          </span>
        </span>
      </div>
    </header>
  );
}
