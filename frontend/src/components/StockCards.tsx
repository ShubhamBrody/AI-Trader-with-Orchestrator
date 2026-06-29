"use client";

import { TrendingUp, TrendingDown } from "lucide-react";

interface StockCardsProps {
  picks?: any[];
}

export default function StockCards({ picks }: StockCardsProps) {
  if (!picks || picks.length === 0) {
    return (
      <div className="bg-surface rounded-lg border border-border p-6">
        <h2 className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide mb-3">
          Today&apos;s Picks
        </h2>
        <p className="text-[var(--text-dim)] text-sm">
          No stocks selected yet. Scout agent runs at 08:30 IST.
        </p>
      </div>
    );
  }

  return (
    <div className="bg-surface rounded-lg border border-border p-6">
      <h2 className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide mb-3">
        Today&apos;s Picks ({picks.length})
      </h2>
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
        {picks.map((pick: any, i: number) => {
          const score = pick.conviction ?? pick.final_score ?? pick.score;
          const isLong = pick.direction === "LONG";
          return (
            <div
              key={i}
              className="bg-surface-alt rounded-lg border border-border p-4 hover:border-indigo-500/50 transition-colors"
            >
              <div className="flex justify-between items-start">
                <div>
                  <div className="flex items-center gap-1.5">
                    <p className="font-bold text-lg">{pick.symbol}</p>
                    <span
                      className={`text-xs px-1.5 py-0.5 rounded flex items-center gap-0.5 ${
                        isLong
                          ? "bg-green-500/20 text-green-400"
                          : "bg-red-500/20 text-red-400"
                      }`}
                    >
                      {isLong ? (
                        <TrendingUp className="w-3 h-3" />
                      ) : (
                        <TrendingDown className="w-3 h-3" />
                      )}
                      {pick.direction}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-dim)] mt-0.5">
                    {pick.instrument_token || pick.instrument_key}
                  </p>
                </div>
                {score != null && (
                  <span className="text-xs bg-indigo-500/20 text-indigo-300 px-2 py-0.5 rounded-full">
                    {(score * 100).toFixed(0)}%
                  </span>
                )}
              </div>
              {(pick.reasoning || pick.reason) && (
                <p className="text-xs text-[var(--text-dim)] mt-2 line-clamp-2">
                  {pick.reasoning || pick.reason}
                </p>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
