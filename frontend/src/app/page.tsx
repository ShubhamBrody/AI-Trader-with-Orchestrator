"use client";

import { useEffect, useState, useRef } from "react";
import Header from "@/components/Header";
import StatusBar from "@/components/StatusBar";
import StockCards from "@/components/StockCards";
import PositionsTable from "@/components/PositionsTable";
import PnLChart from "@/components/PnLChart";
import AgentMonitor from "@/components/AgentMonitor";
import TradeLog from "@/components/TradeLog";
import LiveTerminal from "@/components/LiveTerminal";
import LiveChart from "@/components/LiveChart";
import ThinkingProgress from "@/components/ThinkingProgress";
import { useWebSocket } from "@/hooks/useWebSocket";

export default function Dashboard() {
  const { status, connected } = useWebSocket("ws://localhost:8000/ws");
  const [overview, setOverview] = useState<any>(null);
  const [authenticated, setAuthenticated] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [thinkingSteps, setThinkingSteps] = useState<string[]>([]);

  useEffect(() => {
    fetch("http://localhost:8000/api/auth/status")
      .then((r) => r.json())
      .then((data) => setAuthenticated(data.authenticated ?? false))
      .catch(() => setAuthenticated(false));

    const fetchOverview = () =>
      fetch("http://localhost:8000/api/dashboard/overview")
        .then((r) => r.json())
        .then(setOverview)
        .catch(() => {});

    fetchOverview();
    // Refresh overview every 15s for live capital & P&L
    const interval = setInterval(fetchOverview, 15000);
    return () => clearInterval(interval);
  }, []);

  // Merge WebSocket updates into overview — only for dashboard-relevant channels
  useEffect(() => {
    if (status && status.channel) {
      const ch = status.channel;
      if (ch === "init" || ch === "dashboard") {
        // Full status or dashboard updates — safe to merge
        setOverview((prev: any) => ({ ...prev, ...status }));
      } else if (ch === "agent_status") {
        setOverview((prev: any) => ({
          ...prev,
          agents: { ...prev?.agents, ...status.agents },
        }));
      } else if (ch === "signal") {
        // Don't clobber overview with signal data
        setOverview((prev: any) => ({
          ...prev,
          latest_signal: status,
        }));
      }
      // Ignore order/position channels — they have their own components
    }
  }, [status]);

  const handleModeChange = (newMode: string) => {
    setOverview((prev: any) => ({ ...prev, mode: newMode }));
  };

  const handleScanComplete = (picks: any[]) => {
    setOverview((prev: any) => ({ ...prev, picks }));
  };

  const handleScanStart = () => {
    setThinking(true);
    setThinkingSteps([]);
  };

  const handleScanProgress = (step: string) => {
    setThinkingSteps((prev) => [...prev, step]);
  };

  const handleScanEnd = () => {
    setThinking(false);
    // Auto-dismiss after 3 seconds so user can read the final step
    setTimeout(() => setThinkingSteps([]), 3000);
  };

  return (
    <div className="min-h-screen flex flex-col">
      <Header
        connected={connected}
        mode={overview?.mode}
        authenticated={authenticated}
        marketDataConnected={overview?.market_data_connected}
        onModeChange={handleModeChange}
        onScanComplete={handleScanComplete}
        onScanProgress={handleScanProgress}
        onScanStart={handleScanStart}
        onScanEnd={handleScanEnd}
      />

      <main className="flex-1 p-4 space-y-4 max-w-[1600px] mx-auto w-full">
        {/* Row 1: Status cards */}
        <StatusBar overview={overview} />

        {/* Row 2: Stock picks + Agent monitor */}
        {(thinking || thinkingSteps.length > 0) && (
          <ThinkingProgress steps={thinkingSteps} isActive={thinking} />
        )}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2">
            <StockCards picks={overview?.picks} />
          </div>
          <AgentMonitor agents={overview?.agents} />
        </div>

        {/* Row 3: Live Trading Chart */}
        <LiveChart picks={overview?.picks} />

        {/* Row 4: Live Terminal */}
        <LiveTerminal wsStatus={status} />

        {/* Row 5: Positions + P&L chart */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <PositionsTable />
          <PnLChart />
        </div>

        {/* Row 6: Trade log */}
        <TradeLog />
      </main>
    </div>
  );
}
