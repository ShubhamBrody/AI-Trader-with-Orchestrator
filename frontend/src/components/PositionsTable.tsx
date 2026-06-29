"use client";

import { useEffect, useState } from "react";

interface Position {
  symbol: string;
  quantity: number;
  side: string;
  avg_price: number;
  ltp: number;
  pnl: number;
  product: string;
}

export default function PositionsTable() {
  const [positions, setPositions] = useState<Position[]>([]);

  useEffect(() => {
    const fetchPositions = () => {
      fetch("/api/dashboard/positions")
        .then((r) => r.json())
        .then((data) => setPositions(data.positions || []))
        .catch(() => {});
    };

    fetchPositions();
    const interval = setInterval(fetchPositions, 10000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="bg-surface rounded-lg border border-border p-6">
      <h2 className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide mb-3">
        Open Positions
      </h2>
      {positions.length === 0 ? (
        <p className="text-[var(--text-dim)] text-sm">No open positions</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-[var(--text-dim)] text-xs uppercase">
                <th className="text-left py-2">Symbol</th>
                <th className="text-right py-2">Qty</th>
                <th className="text-right py-2">Avg</th>
                <th className="text-right py-2">LTP</th>
                <th className="text-right py-2">P&L</th>
              </tr>
            </thead>
            <tbody>
              {positions.map((p, i) => (
                <tr key={i} className="border-t border-border">
                  <td className="py-2 font-medium">
                    {p.symbol}
                    <span className="ml-1.5 text-xs text-[var(--text-dim)]">
                      {p.side}
                    </span>
                  </td>
                  <td className="text-right py-2">{p.quantity}</td>
                  <td className="text-right py-2">₹{p.avg_price.toFixed(2)}</td>
                  <td className="text-right py-2">₹{p.ltp.toFixed(2)}</td>
                  <td
                    className={`text-right py-2 font-medium ${
                      p.pnl >= 0 ? "text-profit" : "text-loss"
                    }`}
                  >
                    ₹{p.pnl.toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
