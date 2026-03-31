import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";

interface Props {
  latencies: { step: string; ms: number; ts: number }[];
}

export default function MetricsDashboard({ latencies }: Props) {
  if (latencies.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-spidy-muted text-sm p-8">
        <div className="text-center">
          <p className="text-xl mb-2">📊</p>
          <p>No metrics yet</p>
          <p className="text-xs mt-1">Latency data will appear after tool calls and LLM responses</p>
        </div>
      </div>
    );
  }

  const grouped: Record<string, number[]> = {};
  for (const l of latencies) {
    if (!grouped[l.step]) grouped[l.step] = [];
    grouped[l.step].push(l.ms);
  }

  const chartData = Object.entries(grouped).map(([step, values]) => ({
    step,
    avg: Math.round(values.reduce((a, b) => a + b, 0) / values.length),
    max: Math.round(Math.max(...values)),
    count: values.length,
  }));

  const recent = latencies.slice(-20).reverse();

  return (
    <div className="p-3 space-y-4">
      <div>
        <h3 className="text-xs font-semibold text-gray-300 mb-2">Average Latency by Step</h3>
        <div className="bg-spidy-surface border border-spidy-border rounded p-3" style={{ height: 200 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#2a2d3a" />
              <XAxis dataKey="step" tick={{ fill: "#6b7280", fontSize: 10 }} />
              <YAxis tick={{ fill: "#6b7280", fontSize: 10 }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#1a1d27",
                  border: "1px solid #2a2d3a",
                  borderRadius: 6,
                  fontSize: 11,
                }}
              />
              <Bar dataKey="avg" fill="#6366f1" name="Avg (ms)" radius={[4, 4, 0, 0]} />
              <Bar dataKey="max" fill="#6366f180" name="Max (ms)" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div>
        <h3 className="text-xs font-semibold text-gray-300 mb-2">Recent (last 20)</h3>
        <div className="space-y-1">
          {recent.map((l, i) => (
            <div
              key={i}
              className="flex items-center justify-between bg-spidy-surface border border-spidy-border rounded px-2.5 py-1.5 text-xs"
            >
              <span className="text-gray-300 font-medium">{l.step}</span>
              <span className="text-spidy-accent font-mono">{l.ms.toFixed(0)}ms</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
