import React from "react";

interface Props {
  status: string | null | undefined;
}

export const StatusBadge: React.FC<Props> = ({ status }) => {
  const s = (status || "UNAVAILABLE").toUpperCase();
  let cls = "bg-slate-800 text-slate-300 border-slate-700";
  if (s === "LIVE" || s === "PASS" || s === "OK" || s === "FILLED" || s === "BULLISH") {
    cls = "bg-emerald-950/60 text-emerald-300 border-emerald-700/60";
  } else if (s === "SIMULATED" || s === "PAPER" || s === "HISTORICAL" || s === "NEUTRAL" || s === "REVIEW_REQUIRED") {
    cls = "bg-amber-950/60 text-amber-300 border-amber-700/60";
  } else if (s === "STALE" || s === "BLOCK" || s === "NO_TRADE" || s === "BEARISH" || s === "UNAVAILABLE" || s === "ABSTAINED") {
    cls = "bg-rose-950/60 text-rose-300 border-rose-700/60";
  }
  return (
    <span className={`inline-flex items-center px-2 py-0.5 text-[11px] font-mono font-medium rounded border ${cls}`}>
      {s}
    </span>
  );
};
