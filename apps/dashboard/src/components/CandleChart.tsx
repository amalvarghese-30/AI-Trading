import React, { useEffect, useRef } from "react";
import { CandlestickSeries, ColorType, HistogramSeries, createChart, type UTCTimestamp } from "lightweight-charts";

interface CandleItem {
  time_ms: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number | null;
}

interface Props {
  candles: CandleItem[];
  theme: "dark" | "light";
}

export const CandleChart: React.FC<Props> = ({ candles, theme }) => {
  const containerRef = useRef<HTMLDivElement | null>(null);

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

    const sorted = [...candles].sort((a, b) => a.time_ms - b.time_ms);
    const seen = new Set<number>();
    const cData: { time: UTCTimestamp; open: number; high: number; low: number; close: number }[] = [];
    const vData: { time: UTCTimestamp; value: number; color: string }[] = [];

    for (const c of sorted) {
      const t = Math.floor(c.time_ms / 1000);
      if (seen.has(t)) continue;
      seen.add(t);
      cData.push({ time: t as UTCTimestamp, open: c.open, high: c.high, low: c.low, close: c.close });
      if (c.volume != null) {
        vData.push({
          time: t as UTCTimestamp,
          value: c.volume,
          color: c.close >= c.open ? "rgba(8, 153, 129, 0.35)" : "rgba(242, 54, 69, 0.35)",
        });
      }
    }

    if (cData.length > 0) {
      candleSeries.setData(cData);
      volumeSeries.setData(vData);
      chart.timeScale().fitContent();
    }

    const onResize = () => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.remove();
    };
  }, [candles, theme]);

  return <div ref={containerRef} className="w-full h-[400px]" />;
};
