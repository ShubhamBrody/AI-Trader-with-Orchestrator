"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { Terminal, ChevronDown, ChevronUp, Trash2 } from "lucide-react";

interface LogEntry {
  id: number;
  time: string;
  type: string;
  message: string;
  color: string;
}

const TYPE_COLORS: Record<string, string> = {
  trade_executed: "text-green-400",
  signal: "text-indigo-400",
  risk_approved: "text-green-300",
  risk_rejected: "text-red-400",
  risk_halt: "text-red-500",
  trailing_sl_update: "text-yellow-400",
  order_placed: "text-green-400",
  squareoff_all: "text-orange-400",
  emergency_stop: "text-red-500",
  stock_picks: "text-cyan-400",
  init: "text-[var(--text-dim)]",
  agent_status: "text-[var(--text-dim)]",
};

const TYPE_LABELS: Record<string, string> = {
  trade_executed: "TRADE",
  signal: "SIGNAL",
  risk_approved: "APPROVED",
  risk_rejected: "REJECTED",
  risk_halt: "HALTED",
  trailing_sl_update: "TRAIL SL",
  order_placed: "ORDER",
  squareoff_all: "SQUAREOFF",
  emergency_stop: "EMERGENCY",
  stock_picks: "PICKS",
};

function formatEvent(data: any): LogEntry | null {
  const type = data.type || data.channel || "info";
  const color = TYPE_COLORS[type] || "text-[var(--text-dim)]";
  const label = TYPE_LABELS[type] || type.toUpperCase();
  const now = new Date().toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });

  let message = "";

  switch (type) {
    case "trade_executed":
      message = `${data.action} ${data.instrument_token?.split("|")[1] || data.instrument_token} × ${data.quantity} @ ₹${Number(data.price).toFixed(2)}`;
      break;
    case "signal":
      message = `${data.action} ${data.instrument_token?.split("|")[1] || data.instrument_token} — conf ${(data.confidence * 100).toFixed(0)}% — SL ₹${Number(data.stop_loss).toFixed(2)} → TP ₹${Number(data.target).toFixed(2)} | ${data.reasoning || ""}`;
      break;
    case "risk_approved":
      message = `${data.action} ${data.instrument_token?.split("|")[1] || data.instrument_token} approved by Risk Manager`;
      break;
    case "risk_rejected":
      message = `${data.action} ${data.instrument_token?.split("|")[1] || data.instrument_token} rejected — ${data.reason}`;
      break;
    case "risk_halt":
      message = `Trading halted! ${data.reason} (P&L: ₹${Number(data.pnl).toFixed(2)})`;
      break;
    case "trailing_sl_update":
      message = `${data.instrument_token?.split("|")[1] || data.instrument_token} SL trailed: ₹${Number(data.old_sl).toFixed(2)} → ₹${Number(data.new_sl).toFixed(2)} (price: ₹${Number(data.current_price).toFixed(2)})`;
      break;
    case "order_placed":
      message = `Order ${data.order_id} placed: ${data.action} ${data.instrument_token?.split("|")[1] || data.instrument_token} × ${data.quantity} @ ₹${Number(data.price).toFixed(2)}`;
      break;
    case "squareoff_all":
      message = `All positions squared off — ${data.success ? "success" : "failed"}`;
      break;
    case "emergency_stop":
      message = "EMERGENCY STOP executed — all positions closed, trading halted";
      break;
    case "stock_picks":
      if (data.picks) {
        const symbols = data.picks.map((p: any) => p.symbol).join(", ");
        message = `Scout picked ${data.picks.length} stocks: ${symbols}`;
      }
      break;
    default:
      // Skip agent_status and init channel messages (too noisy)
      if (data.channel === "agent_status" || data.channel === "init") return null;
      if (data.channel === "dashboard" && data.type) {
        // Re-process dashboard wrapper
        return formatEvent(data);
      }
      return null;
  }

  if (!message) return null;

  return {
    id: Date.now() + Math.random(),
    time: now,
    type: label,
    message,
    color,
  };
}

interface LiveTerminalProps {
  wsStatus: any; // Latest WebSocket message from useWebSocket
}

export default function LiveTerminal({ wsStatus }: LiveTerminalProps) {
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [expanded, setExpanded] = useState(true);
  const [autoScroll, setAutoScroll] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);
  const idRef = useRef(0);

  // Process incoming WS events
  useEffect(() => {
    if (!wsStatus) return;

    const entry = formatEvent(wsStatus);
    if (!entry) return;

    entry.id = ++idRef.current;
    setEntries((prev) => {
      const next = [...prev, entry];
      // Keep max 200 entries
      return next.length > 200 ? next.slice(-200) : next;
    });
  }, [wsStatus]);

  // Auto-scroll
  useEffect(() => {
    if (autoScroll && scrollRef.current && expanded) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [entries, autoScroll, expanded]);

  const handleScroll = useCallback(() => {
    if (!scrollRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = scrollRef.current;
    setAutoScroll(scrollHeight - scrollTop - clientHeight < 40);
  }, []);

  const handleClear = useCallback(() => {
    setEntries([]);
    idRef.current = 0;
  }, []);

  return (
    <div className="bg-surface rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-border">
        <button
          onClick={() => setExpanded((v) => !v)}
          className="flex items-center gap-2 hover:text-indigo-300 transition-colors"
        >
          <Terminal className="w-4 h-4 text-green-400" />
          <span className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide">
            Live Terminal
          </span>
          {entries.length > 0 && (
            <span className="text-xs bg-indigo-500/20 text-indigo-300 px-1.5 py-0.5 rounded-full">
              {entries.length}
            </span>
          )}
          {expanded ? (
            <ChevronUp className="w-3.5 h-3.5 text-[var(--text-dim)]" />
          ) : (
            <ChevronDown className="w-3.5 h-3.5 text-[var(--text-dim)]" />
          )}
        </button>
        {expanded && entries.length > 0 && (
          <button
            onClick={handleClear}
            className="text-[var(--text-dim)] hover:text-red-400 transition-colors"
            title="Clear terminal"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {/* Terminal body */}
      {expanded && (
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          className="h-64 overflow-y-auto bg-[#0a0a14] font-mono text-xs leading-relaxed px-4 py-2"
        >
          {entries.length === 0 ? (
            <p className="text-[var(--text-dim)] italic">
              Waiting for events… AI decisions, trades, and signals will appear
              here in real time.
            </p>
          ) : (
            entries.map((e) => (
              <div key={e.id} className="flex gap-2 py-0.5">
                <span className="text-[var(--text-dim)] flex-shrink-0 select-none">
                  {e.time}
                </span>
                <span
                  className={`flex-shrink-0 font-bold w-20 text-right ${e.color}`}
                >
                  [{e.type}]
                </span>
                <span className="text-[var(--text)]">{e.message}</span>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
