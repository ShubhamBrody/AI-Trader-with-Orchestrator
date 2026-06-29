"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Play,
  Activity,
  Wifi,
  WifiOff,
} from "lucide-react";

interface HeaderProps {
  connected: boolean;
  mode?: string;
  authenticated?: boolean;
  marketDataConnected?: boolean;
  onModeChange?: (newMode: string) => void;
  onScanComplete?: (picks: any[]) => void;
  onScanProgress?: (step: string) => void;
  onScanStart?: () => void;
  onScanEnd?: () => void;
}

export default function Header({ connected, mode, authenticated, marketDataConnected, onModeChange, onScanComplete, onScanProgress, onScanStart, onScanEnd }: HeaderProps) {
  const handleEmergencyStop = async () => {
    if (!confirm("EMERGENCY STOP: Close all positions and halt trading?")) return;
    await fetch("http://localhost:8000/api/agents/emergency-stop", { method: "POST" });
  };

  const handleResume = async () => {
    await fetch("http://localhost:8000/api/agents/resume", { method: "POST" });
  };

  const [scanning, setScanning] = useState(false);

  const handleScan = async () => {
    setScanning(true);
    onScanStart?.();
    try {
      const resp = await fetch("http://localhost:8000/api/agents/scan/stream");
      if (!resp.ok || !resp.body) throw new Error("SSE failed");

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // Parse SSE frames from buffer
        const lines = buffer.split("\n\n");
        buffer = lines.pop() ?? "";

        for (const frame of lines) {
          const dataLine = frame
            .split("\n")
            .find((l) => l.startsWith("data: "));
          if (!dataLine) continue;
          const payload = JSON.parse(dataLine.slice(6));
          if (payload.type === "progress") {
            onScanProgress?.(payload.message);
          } else if (payload.type === "done") {
            onScanComplete?.(payload.picks || []);
          }
        }
      }
    } catch {}
    setScanning(false);
    onScanEnd?.();
  };

  const handleLogin = () => {
    window.location.href = "http://localhost:8000/api/auth/login";
  };

  const handleModeToggle = async () => {
    const newMode = mode === "sandbox" ? "live" : "sandbox";
    const warning =
      newMode === "live"
        ? "Switch to LIVE mode? Real money will be used for trading."
        : "Switch to SANDBOX mode? Trading will use simulated data.";
    if (!confirm(warning)) return;

    try {
      const resp = await fetch("http://localhost:8000/api/settings/mode", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: newMode }),
      });
      if (resp.ok) {
        onModeChange?.(newMode);
      }
    } catch {}
  };

  return (
    <header className="bg-surface border-b border-border px-6 py-3 flex items-center justify-between">
      <div className="flex items-center gap-3">
        <Activity className="text-indigo-400 w-6 h-6" />
        <h1 className="text-xl font-bold">AI Trader</h1>
        {mode && (
          <button
            onClick={handleModeToggle}
            title={`Click to switch to ${mode === "sandbox" ? "LIVE" : "SANDBOX"} mode`}
            className={`text-xs px-2 py-0.5 rounded-full font-medium uppercase cursor-pointer
              transition-colors hover:ring-2 hover:ring-offset-1 hover:ring-offset-transparent ${
              mode === "sandbox"
                ? "bg-yellow-500/20 text-yellow-400 hover:ring-yellow-500/50"
                : "bg-green-500/20 text-green-400 hover:ring-green-500/50"
            }`}
          >
            {mode}
          </button>
        )}
      </div>

      <div className="flex items-center gap-3">
        {authenticated === false && (
          <button
            onClick={handleLogin}
            className="px-3 py-1.5 text-sm bg-amber-600 hover:bg-amber-700 rounded-md flex items-center gap-1.5 transition-colors font-semibold"
          >
            Login with Upstox
          </button>
        )}
        {authenticated && (
          <span className="text-xs px-2 py-0.5 rounded-full bg-green-500/20 text-green-400 font-medium">
            Upstox Connected
          </span>
        )}

        <button
          onClick={handleScan}
          disabled={scanning}
          className="px-3 py-1.5 text-sm bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-wait rounded-md flex items-center gap-1.5 transition-colors"
        >
          <Play className="w-3.5 h-3.5" /> {scanning ? "Scanning..." : "Scan"}
        </button>

        <button
          onClick={handleResume}
          className="px-3 py-1.5 text-sm bg-green-600 hover:bg-green-700 rounded-md flex items-center gap-1.5 transition-colors"
        >
          <Play className="w-3.5 h-3.5" /> Resume
        </button>

        <button
          onClick={handleEmergencyStop}
          className="px-3 py-1.5 text-sm bg-red-600 hover:bg-red-700 rounded-md flex items-center gap-1.5 transition-colors font-semibold"
        >
          <AlertTriangle className="w-3.5 h-3.5" /> STOP
        </button>

        <div className="flex items-center gap-1.5 ml-2 text-sm">
          {connected && marketDataConnected ? (
            <>
              <Wifi className="w-4 h-4 text-green-400" />
              <span className="text-green-400">Live</span>
            </>
          ) : connected ? (
            <>
              <Wifi className="w-4 h-4 text-yellow-400" />
              <span className="text-yellow-400">Connected</span>
            </>
          ) : (
            <>
              <WifiOff className="w-4 h-4 text-red-400" />
              <span className="text-red-400">Offline</span>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
