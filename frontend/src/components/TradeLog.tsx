"use client";

import { useEffect, useState } from "react";

interface Trade {
  id: number;
  symbol: string;
  transaction_type: string;
  signal_action: string;
  quantity: number;
  price: number;
  average_price: number | null;
  trigger_price: number | null;
  realized_pnl: number;
  estimated_charges: number;
  signal_confidence: number;
  status: string;
  is_closed: boolean;
  created_at: string | null;
  filled_at: string | null;
  closed_at: string | null;
}

export default function TradeLog() {
  const [trades, setTrades] = useState<Trade[]>([]);

  useEffect(() => {
    const fetchTrades = () => {
      fetch("/api/trades/today")
        .then((r) => r.json())
        .then((data) => setTrades(data.trades || []))
        .catch(() => {});
    };

    fetchTrades();
    const interval = setInterval(fetchTrades, 15000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="bg-surface rounded-lg border border-border p-6">
      <h2 className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide mb-3">
        Trade Log
      </h2>
      {trades.length === 0 ? (
        <p className="text-[var(--text-dim)] text-sm">No trades today</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-[var(--text-dim)] text-xs uppercase">
                <th className="text-left py-2">Time</th>
                <th className="text-left py-2">Symbol</th>
                <th className="text-left py-2">Side</th>
                <th className="text-right py-2">Qty</th>
                <th className="text-right py-2">Price</th>
                <th className="text-right py-2">Avg</th>
                <th className="text-right py-2">P&L</th>
                <th className="text-right py-2">Charges</th>
                <th className="text-right py-2">Conf</th>
                <th className="text-left py-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((t) => {
                const side = t.signal_action || t.transaction_type;
                return (
                  <tr key={t.id} className="border-t border-border">
                    <td className="py-2 text-[var(--text-dim)] text-xs">
                      {t.created_at
                        ? new Date(t.created_at).toLocaleTimeString("en-IN", {
                            hour: "2-digit",
                            minute: "2-digit",
                          })
                        : "—"}
                    </td>
                    <td className="py-2 font-medium">{t.symbol}</td>
                    <td className="py-2">
                      <span
                        className={`text-xs px-1.5 py-0.5 rounded ${
                          side === "BUY"
                            ? "bg-green-500/20 text-green-400"
                            : "bg-red-500/20 text-red-400"
                        }`}
                      >
                        {side}
                      </span>
                    </td>
                    <td className="text-right py-2">{t.quantity}</td>
                    <td className="text-right py-2">
                      ₹{t.price?.toFixed(2) ?? "—"}
                    </td>
                    <td className="text-right py-2">
                      {t.average_price ? `₹${t.average_price.toFixed(2)}` : "—"}
                    </td>
                    <td
                      className={`text-right py-2 font-medium ${
                        (t.realized_pnl ?? 0) >= 0 ? "text-profit" : "text-loss"
                      }`}
                    >
                      ₹{t.realized_pnl?.toFixed(2) ?? "0.00"}
                    </td>
                    <td className="text-right py-2 text-[var(--text-dim)]">
                      ₹{t.estimated_charges?.toFixed(2) ?? "0.00"}
                    </td>
                    <td className="text-right py-2 text-[var(--text-dim)]">
                      {t.signal_confidence
                        ? `${(t.signal_confidence * 100).toFixed(0)}%`
                        : "—"}
                    </td>
                    <td className="py-2">
                      <span
                        className={`text-xs ${
                          t.is_closed
                            ? "text-[var(--text-dim)]"
                            : "text-yellow-400"
                        }`}
                      >
                        {t.status}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
