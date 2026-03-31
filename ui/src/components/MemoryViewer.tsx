import { useState, useEffect, useCallback } from "react";
import type { MemoryFact } from "../types";

export default function MemoryViewer() {
  const [facts, setFacts] = useState<MemoryFact[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);

  const loadFacts = useCallback(async (query: string) => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (query) params.set("q", query);
      params.set("limit", "50");
      const res = await fetch(`/api/memory?${params}`);
      const data = await res.json();
      setFacts(data);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFacts("");
  }, [loadFacts]);

  const handleSearch = () => {
    loadFacts(search);
  };

  const handleDelete = async (id: number) => {
    await fetch(`/api/memory/${id}`, { method: "DELETE" });
    setFacts((prev) => prev.filter((f) => f.id !== id));
  };

  return (
    <div className="p-3">
      <div className="flex gap-2 mb-3">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleSearch()}
          placeholder="Search memories..."
          className="flex-1 bg-spidy-bg border border-spidy-border rounded px-2.5 py-1.5 text-xs text-gray-100 placeholder-spidy-muted focus:outline-none focus:border-spidy-accent"
        />
        <button
          onClick={handleSearch}
          className="px-3 py-1.5 bg-spidy-accent/20 text-spidy-accent border border-spidy-accent/30 rounded text-xs font-medium hover:bg-spidy-accent/30 transition-colors"
        >
          Search
        </button>
      </div>

      {loading && <p className="text-xs text-spidy-muted">Loading...</p>}

      {facts.length === 0 && !loading && (
        <div className="text-center text-spidy-muted text-sm py-8">
          <p className="text-xl mb-2">🧠</p>
          <p>No memories stored yet</p>
        </div>
      )}

      <div className="space-y-2">
        {facts.map((fact) => (
          <div
            key={fact.id}
            className="bg-spidy-surface border border-spidy-border rounded p-2.5 group"
          >
            <div className="flex items-start justify-between gap-2">
              <p className="text-xs text-gray-300 flex-1">{fact.text}</p>
              <button
                onClick={() => handleDelete(fact.id)}
                className="text-spidy-muted hover:text-spidy-red text-xs opacity-0 group-hover:opacity-100 transition-opacity flex-shrink-0"
                title="Delete"
              >
                ✕
              </button>
            </div>
            <div className="flex gap-3 mt-1.5 text-[10px] text-spidy-muted">
              <span>ID: {fact.id}</span>
              {fact.rank != null && <span>Rank: {fact.rank.toFixed(2)}</span>}
              {fact.created_at && (
                <span>{new Date(fact.created_at * 1000).toLocaleDateString()}</span>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
