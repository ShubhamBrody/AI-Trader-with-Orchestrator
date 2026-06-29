"use client";

interface StatusBarProps {
  overview: any;
}

function StatCard({
  label,
  value,
  subValue,
  color,
}: {
  label: string;
  value: string | number;
  subValue?: string;
  color?: string;
}) {
  return (
    <div className="bg-surface rounded-lg border border-border p-4">
      <p className="text-xs text-[var(--text-dim)] uppercase tracking-wide">
        {label}
      </p>
      <p className={`text-2xl font-bold mt-1 ${color || "text-white"}`}>
        {value}
      </p>
      {subValue && (
        <p className="text-xs text-[var(--text-dim)] mt-0.5">{subValue}</p>
      )}
    </div>
  );
}

export default function StatusBar({ overview }: StatusBarProps) {
  if (!overview) {
    return (
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <div
            key={i}
            className="bg-surface rounded-lg border border-border p-4 animate-pulse h-20"
          />
        ))}
      </div>
    );
  }

  const netPnl = overview.net_pnl ?? 0;
  const pnlColor = netPnl >= 0 ? "text-profit" : "text-loss";
  const capital = overview.capital ?? 0;
  const marginSub = overview.available_margin
    ? `Margin: ₹${overview.available_margin.toLocaleString()}`
    : undefined;

  // Market status: check both orchestrator flag AND market data connection
  const mdConnected = overview.market_data_connected;
  const marketActive = overview.market_active;
  let marketLabel = "CLOSED";
  let marketColor = "text-[var(--text-dim)]";
  if (marketActive && mdConnected) {
    marketLabel = "LIVE";
    marketColor = "text-profit";
  } else if (marketActive) {
    marketLabel = "OPEN (no data)";
    marketColor = "text-yellow-400";
  }

  return (
    <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
      <StatCard
        label="Capital"
        value={`₹${capital.toLocaleString()}`}
        subValue={marginSub}
      />
      <StatCard
        label="Net P&L"
        value={`₹${netPnl.toFixed(2)}`}
        color={pnlColor}
        subValue={
          overview.positions_pnl
            ? `Open: ₹${overview.positions_pnl.toFixed(2)}`
            : undefined
        }
      />
      <StatCard label="Trades Today" value={overview.trades_today ?? 0} />
      <StatCard
        label="Gross P&L"
        value={`₹${(overview.gross_pnl ?? 0).toFixed(2)}`}
        color={(overview.gross_pnl ?? 0) >= 0 ? "text-profit" : "text-loss"}
      />
      <StatCard
        label="Charges"
        value={`₹${(overview.total_charges ?? 0).toFixed(2)}`}
        color="text-yellow-400"
      />
      <StatCard
        label="Market"
        value={marketLabel}
        color={marketColor}
        subValue={
          overview.instruments_subscribed
            ? `${overview.instruments_subscribed} instruments`
            : undefined
        }
      />
    </div>
  );
}
