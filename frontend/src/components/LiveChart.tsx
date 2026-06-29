"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { BarChart3, ChevronDown } from "lucide-react";

/* ──────────────────────────────────────────
   Types
   ────────────────────────────────────────── */

interface CandleData {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

interface PriceLevel {
  price: number;
  label: string; // ENTRY | SL | TP
  color: string;
  side: string;
}

interface ChartPayload {
  instrument_key: string;
  candles: CandleData[];
  ltp: number;
  levels: PriceLevel[];
  signal: any | null;
}

interface LiveChartProps {
  picks?: any[];
}

/* ──────────────────────────────────────────
   Component
   ────────────────────────────────────────── */

export default function LiveChart({ picks }: LiveChartProps) {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<any>(null);
  const candleSeriesRef = useRef<any>(null);
  const volumeSeriesRef = useRef<any>(null);
  const priceLinesRef = useRef<any[]>([]);
  const intervalRef = useRef<ReturnType<typeof setInterval>>();

  const [selected, setSelected] = useState<string>("");
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [ltp, setLtp] = useState<number>(0);
  const [signal, setSignal] = useState<any>(null);
  const [hasCandles, setHasCandles] = useState(true);

  const instruments: { symbol: string; key: string }[] = (picks || []).map(
    (p: any) => ({
      symbol: p.symbol,
      key: p.instrument_token || p.instrument_key || "",
    })
  );

  // Auto-select first instrument
  useEffect(() => {
    if (!selected && instruments.length > 0) {
      setSelected(instruments[0].key);
    }
  }, [instruments, selected]);

  /* ── Create chart once ─────────────────── */
  useEffect(() => {
    if (!chartContainerRef.current) return;

    let destroyed = false;
    let resizeObs: ResizeObserver | undefined;

    import("lightweight-charts").then(({ createChart, ColorType }) => {
      if (destroyed || !chartContainerRef.current) return;

      const chart = createChart(chartContainerRef.current, {
        width: chartContainerRef.current.clientWidth,
        height: 400,
        layout: {
          background: { type: ColorType.Solid, color: "#0a0a14" },
          textColor: "#8888a0",
          fontSize: 12,
        },
        grid: {
          vertLines: { color: "#1e1e2e" },
          horzLines: { color: "#1e1e2e" },
        },
        crosshair: {
          mode: 0,
          vertLine: { color: "#6366f180", width: 1, style: 2 },
          horzLine: { color: "#6366f180", width: 1, style: 2 },
        },
        rightPriceScale: {
          borderColor: "#313145",
          scaleMargins: { top: 0.1, bottom: 0.25 },
        },
        timeScale: {
          borderColor: "#313145",
          timeVisible: true,
          secondsVisible: false,
        },
      });

      const candleSeries = chart.addCandlestickSeries({
        upColor: "#22c55e",
        downColor: "#ef4444",
        borderDownColor: "#ef4444",
        borderUpColor: "#22c55e",
        wickDownColor: "#ef444499",
        wickUpColor: "#22c55e99",
      });

      const volumeSeries = chart.addHistogramSeries({
        color: "#6366f140",
        priceFormat: { type: "volume" },
        priceScaleId: "",
      });
      volumeSeries.priceScale().applyOptions({
        scaleMargins: { top: 0.8, bottom: 0 },
      });

      chartRef.current = chart;
      candleSeriesRef.current = candleSeries;
      volumeSeriesRef.current = volumeSeries;

      resizeObs = new ResizeObserver(() => {
        if (chartContainerRef.current) {
          chart.applyOptions({ width: chartContainerRef.current.clientWidth });
        }
      });
      resizeObs.observe(chartContainerRef.current);
    });

    return () => {
      destroyed = true;
      resizeObs?.disconnect();
      chartRef.current?.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      volumeSeriesRef.current = null;
    };
  }, []);

  /* ── Fetch & render candle data ────────── */
  const fetchChart = useCallback(async () => {
    if (!selected || !candleSeriesRef.current) return;

    try {
      const resp = await fetch(
        `http://localhost:8000/api/dashboard/chart/${encodeURIComponent(selected)}?n=200`
      );
      if (!resp.ok) return;
      const data: ChartPayload = await resp.json();

      setLtp(data.ltp);
      setSignal(data.signal);

      if (data.candles.length > 0) {
        setHasCandles(true);
        candleSeriesRef.current.setData(data.candles);
        volumeSeriesRef.current?.setData(
          data.candles.map((c) => ({
            time: c.time,
            value: c.volume,
            color: c.close >= c.open ? "#22c55e30" : "#ef444430",
          }))
        );
        chartRef.current?.timeScale().scrollToRealTime();
      } else {
        setHasCandles(false);
      }

      // Remove old price lines
      for (const pl of priceLinesRef.current) {
        try {
          candleSeriesRef.current.removePriceLine(pl);
        } catch {
          /* already removed */
        }
      }
      priceLinesRef.current = [];

      // Draw SL / TP / ENTRY lines
      for (const lvl of data.levels) {
        const line = candleSeriesRef.current.createPriceLine({
          price: lvl.price,
          color: lvl.color,
          lineWidth: 2,
          lineStyle: lvl.label === "ENTRY" ? 0 : 2, // solid for entry, dashed for SL/TP
          axisLabelVisible: true,
          title: lvl.label,
        });
        priceLinesRef.current.push(line);
      }
    } catch {
      /* network error */
    }
  }, [selected]);

  // Initial fetch + polling every 5 seconds
  useEffect(() => {
    fetchChart();
    intervalRef.current = setInterval(fetchChart, 5000);
    return () => clearInterval(intervalRef.current);
  }, [fetchChart]);

  /* ── Render ────────────────────────────── */
  const selectedSymbol =
    instruments.find((i) => i.key === selected)?.symbol || "—";

  return (
    <div className="bg-surface rounded-lg border border-border overflow-hidden">
      {/* Header row */}
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-border">
        <div className="flex items-center gap-3">
          <BarChart3 className="w-4 h-4 text-indigo-400" />
          <span className="text-sm font-semibold text-[var(--text-dim)] uppercase tracking-wide">
            Live Chart
          </span>

          {/* Instrument picker */}
          {instruments.length > 0 && (
            <div className="relative">
              <button
                onClick={() => setDropdownOpen((v) => !v)}
                className="flex items-center gap-1 text-sm font-bold text-indigo-300 hover:text-indigo-200 transition-colors"
              >
                {selectedSymbol}
                <ChevronDown className="w-3.5 h-3.5" />
              </button>
              {dropdownOpen && (
                <div className="absolute top-full left-0 mt-1 z-20 bg-surface-alt border border-border rounded-md shadow-lg min-w-[160px]">
                  {instruments.map((inst) => (
                    <button
                      key={inst.key}
                      onClick={() => {
                        setSelected(inst.key);
                        setDropdownOpen(false);
                      }}
                      className={`block w-full text-left px-3 py-1.5 text-sm hover:bg-indigo-500/10 transition-colors ${
                        inst.key === selected
                          ? "text-indigo-300 font-bold"
                          : "text-[var(--text)]"
                      }`}
                    >
                      {inst.symbol}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* LTP + signal badge */}
        <div className="flex items-center gap-3">
          {ltp > 0 && (
            <span className="text-sm font-mono font-bold">
              ₹{ltp.toFixed(2)}
            </span>
          )}
          {signal && signal.action !== "HOLD" && (
            <span
              className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                signal.action === "BUY"
                  ? "bg-green-500/20 text-green-400"
                  : "bg-red-500/20 text-red-400"
              }`}
            >
              {signal.action} • {(signal.confidence * 100).toFixed(0)}%
            </span>
          )}
        </div>
      </div>

      {/* Chart */}
      <div className="relative">
        <div ref={chartContainerRef} className="w-full" />
        {!hasCandles && (
          <div className="absolute inset-0 flex items-center justify-center bg-[#0a0a14]/80">
            <div className="text-center">
              <p className="text-[var(--text-dim)] text-sm">
                {instruments.length === 0
                  ? "Run a Scan to load instruments"
                  : "Waiting for market data..."}
              </p>
              <p className="text-[var(--text-dim)] text-xs mt-1 opacity-60">
                Chart will populate when live candles stream in
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Legend */}
      <div className="flex items-center gap-4 px-4 py-2 border-t border-border text-xs text-[var(--text-dim)]">
        <span className="flex items-center gap-1">
          <span className="inline-block w-3 h-0.5 bg-indigo-500 rounded" />
          Entry
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block w-3 h-0.5 bg-red-500 rounded border-dashed" style={{ borderTop: "2px dashed #ef4444", height: 0 }} />
          Stop Loss
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block w-3 h-0.5 bg-green-500 rounded border-dashed" style={{ borderTop: "2px dashed #22c55e", height: 0 }} />
          Take Profit
        </span>
      </div>
    </div>
  );
}
