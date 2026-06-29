"use client";

interface AgentMonitorProps {
  agents?: Record<
    string,
    { status: string; last_run?: string; error?: string }
  >;
}

const AGENT_LABELS: Record<string, string> = {
  scout: "Scout (Stock Picker)",
  analyst: "Market Analyst",
  executor: "Trade Executor",
  risk_manager: "Risk Manager",
};

const STATUS_COLORS: Record<string, string> = {
  IDLE: "bg-gray-500",
  RUNNING: "bg-green-500 animate-pulse",
  ERROR: "bg-red-500",
  STOPPED: "bg-yellow-500",
};

export default function AgentMonitor({ agents }: AgentMonitorProps) {
  return (
    <div className="bg-surface rounded-lg border border-border p-6">
      <h2 className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide mb-3">
        Agents
      </h2>
      <div className="space-y-3">
        {Object.entries(AGENT_LABELS).map(([key, label]) => {
          const agent = agents?.[key];
          const status = agent?.status ?? "UNKNOWN";

          return (
            <div
              key={key}
              className="flex items-center justify-between py-2 border-b border-border last:border-0"
            >
              <div className="flex items-center gap-2.5">
                <span
                  className={`w-2.5 h-2.5 rounded-full ${
                    STATUS_COLORS[status] ?? "bg-gray-600"
                  }`}
                />
                <span className="text-sm font-medium">{label}</span>
              </div>
              <div className="text-right">
                <span className="text-xs text-[var(--text-dim)]">{status}</span>
                {agent?.error && (
                  <p className="text-xs text-red-400 mt-0.5 max-w-[180px] truncate">
                    {agent.error}
                  </p>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
