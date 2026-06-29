"use client";

import { useEffect, useRef, useState } from "react";

export default function PnLChart() {
  const chartRef = useRef<HTMLDivElement>(null);
  const [performance, setPerformance] = useState<any[]>([]);

  useEffect(() => {
    fetch("/api/trades/performance?days=30")
      .then((r) => r.json())
      .then((data) => setPerformance(data.records || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!chartRef.current || performance.length === 0) return;

    let chart: any;

    import("lightweight-charts").then(({ createChart }) => {
      if (!chartRef.current) return;

      chart = createChart(chartRef.current, {
        width: chartRef.current.clientWidth,
        height: 250,
        layout: {
          background: { color: "#1e1e2e" },
          textColor: "#8888a0",
        },
        grid: {
          vertLines: { color: "#313145" },
          horzLines: { color: "#313145" },
        },
        rightPriceScale: { borderColor: "#313145" },
        timeScale: { borderColor: "#313145" },
      });

      const series = chart.addHistogramSeries({
        priceFormat: { type: "price", precision: 2 },
      });

      const data = performance
        .sort((a: any, b: any) => a.date.localeCompare(b.date))
        .map((r: any) => ({
          time: r.date,
          value: r.net_pnl,
          color: r.net_pnl >= 0 ? "#22c55e" : "#ef4444",
        }));

      series.setData(data);
      chart.timeScale().fitContent();

      const resizeObserver = new ResizeObserver(() => {
        if (chartRef.current) {
          chart.applyOptions({ width: chartRef.current.clientWidth });
        }
      });
      resizeObserver.observe(chartRef.current);

      return () => {
        resizeObserver.disconnect();
        chart.remove();
      };
    });

    return () => {
      chart?.remove();
    };
  }, [performance]);

  return (
    <div className="bg-surface rounded-lg border border-border p-6">
      <h2 className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide mb-3">
        Daily P&L (Last 30 days)
      </h2>
      {performance.length === 0 ? (
        <p className="text-[var(--text-dim)] text-sm">No performance data yet</p>
      ) : (
        <div ref={chartRef} />
      )}
    </div>
  );
}
