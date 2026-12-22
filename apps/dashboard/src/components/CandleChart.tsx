import React, { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";

export interface CandleItem {
  time_ms: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number | null;
}

export interface LiveTick {
  time_ms: number;
  price: number;
  volume?: number | null;
  data_status?: string;
}

interface Props {
  candles: CandleItem[];
  liveTick?: LiveTick | null;
  timeframeSeconds?: number;
  theme: "dark" | "light";
  chartKey?: string;
}

/**
 * Renders OHLCV candles from the authenticated StillWorks MCX Gateway API
 * using the lightweight-charts canvas library (no TradingView widgets/embeds/feeds).
 * Keeps a stable chart instance and applies live ticks incrementally via .update().
 */
export const CandleChart: React.FC<Props> = ({
  candles,
  liveTick = null,
  timeframeSeconds = 900,
  theme,
  chartKey = "default",
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const lastBarRef = useRef<{ time: number; open: number; high: number; low: number; close: number; volume: number | null } | null>(null);

  // Create chart instance once per theme
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const isDark = theme === "dark";
    const chart = createChart(el, {
      width: el.clientWidth,
      height: 400,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? "#131722" : "#ffffff" },
        textColor: isDark ? "#868993" : "#5d606b",
      },
      grid: {
        vertLines: { color: isDark ? "#1e222d" : "#eef1f8" },
        horzLines: { color: isDark ? "#1e222d" : "#eef1f8" },
      },
      timeScale: {
        borderColor: isDark ? "#2a2e39" : "#e0e3eb",
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: (time: number) => {
          const d = new Date(time * 1000);
          return d.toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false });
        },
      },
      localization: {
        timeFormatter: (time: number) => {
          const d = new Date(time * 1000);
          return d.toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) + " IST";
        },
      },
      rightPriceScale: {
        borderColor: isDark ? "#2a2e39" : "#e0e3eb",
      },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "#089981",
      downColor: "#f23645",
      borderVisible: false,
      wickUpColor: "#089981",
      wickDownColor: "#f23645",
    });

    const volumeSeries = chart.addSeries(HistogramSeries, {
      color: "#2962ff",
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;
    volumeSeriesRef.current = volumeSeries;

    const onResize = () => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      volumeSeriesRef.current = null;
      lastBarRef.current = null;
    };
  }, [theme]);

  // Load/replace historical candles without recreating chart instance
  useEffect(() => {
    const cs = candleSeriesRef.current;
    const vs = volumeSeriesRef.current;
    if (!cs || !vs) return;

    const sorted = [...candles].sort((a, b) => a.time_ms - b.time_ms);
    const seen = new Set<number>();
    const cData: { time: UTCTimestamp; open: number; high: number; low: number; close: number }[] = [];
    const vData: { time: UTCTimestamp; value: number; color: string }[] = [];

    for (const c of sorted) {
      if (!Number.isFinite(c.open) || !Number.isFinite(c.high) || !Number.isFinite(c.low) || !Number.isFinite(c.close)) {
        continue;
      }
      const t = Math.floor(c.time_ms / 1000);
      if (!Number.isFinite(t) || seen.has(t)) continue;
      seen.add(t);
      const hi = Math.max(c.open, c.high, c.low, c.close);
      const lo = Math.min(c.open, c.high, c.low, c.close);
      cData.push({ time: t as UTCTimestamp, open: c.open, high: hi, low: lo, close: c.close });
      if (c.volume != null && Number.isFinite(c.volume)) {
        vData.push({
          time: t as UTCTimestamp,
          value: c.volume,
          color: c.close >= c.open ? "rgba(8, 153, 129, 0.35)" : "rgba(242, 54, 69, 0.35)",
        });
      }
    }

    cs.setData(cData);
    vs.setData(vData);
    if (cData.length > 0) {
      const last = cData[cData.length - 1];
      const lastVol = vData.length > 0 && vData[vData.length - 1].time === last.time ? vData[vData.length - 1].value : null;
      lastBarRef.current = {
        time: Number(last.time),
        open: last.open,
        high: last.high,
        low: last.low,
        close: last.close,
        volume: lastVol,
      };
      chartRef.current?.timeScale().fitContent();
    } else {
      lastBarRef.current = null;
    }
  }, [candles, chartKey, theme]);

  // Apply incremental live ticks in place (never recreates chart)
  useEffect(() => {
    const cs = candleSeriesRef.current;
    const vs = volumeSeriesRef.current;
    if (!cs || !vs || !liveTick || !Number.isFinite(liveTick.price) || liveTick.price <= 0) return;

    const bucketS = Math.max(60, Math.floor(timeframeSeconds));
    const tickSec = Math.floor(liveTick.time_ms / 1000);
    if (!Number.isFinite(tickSec) || tickSec <= 0) return;
    const barTime = Math.floor(tickSec / bucketS) * bucketS;

    const prev = lastBarRef.current;
    // Ignore out-of-order ticks older than the active bar
    if (prev && barTime < prev.time) return;

    let nextBar: { time: number; open: number; high: number; low: number; close: number; volume: number | null };
    if (!prev || barTime > prev.time) {
      nextBar = {
        time: barTime,
        open: liveTick.price,
        high: liveTick.price,
        low: liveTick.price,
        close: liveTick.price,
        // Do not seed a new bar with cumulative day volume from quote snapshots
        volume: null,
      };
    } else {
      nextBar = {
        time: prev.time,
        open: prev.open,
        high: Math.max(prev.high, liveTick.price),
        low: Math.min(prev.low, liveTick.price),
        close: liveTick.price,
        // Keep per-bar candle volume intact; live SSE quotes report cumulative day volume
        volume: prev.volume,
      };
    }

    lastBarRef.current = nextBar;
    cs.update({
      time: nextBar.time as UTCTimestamp,
      open: nextBar.open,
      high: nextBar.high,
      low: nextBar.low,
      close: nextBar.close,
    });
    if (nextBar.volume != null && Number.isFinite(nextBar.volume)) {
      vs.update({
        time: nextBar.time as UTCTimestamp,
        value: nextBar.volume,
        color: nextBar.close >= nextBar.open ? "rgba(8, 153, 129, 0.35)" : "rgba(242, 54, 69, 0.35)",
      });
    }
  }, [liveTick, timeframeSeconds]);

  return <div ref={containerRef} className="w-full h-[400px]" />;
};
