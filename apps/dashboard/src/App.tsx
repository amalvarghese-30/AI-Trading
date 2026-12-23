import React, { useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "./api";
import { CandleChart, type LiveTick } from "./components/CandleChart";
import { StatusBadge } from "./components/StatusBadge";

type ViewId = "terminal" | "options" | "orders" | "portfolio" | "agents" | "risk" | "quant" | "research_lab" | "whatsapp";

export function App() {
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [view, setView] = useState<ViewId>("terminal");
  const [symbol, setSymbol] = useState<"CRUDEOIL" | "CRUDEOILM">("CRUDEOIL");
  const [timeframe, setTimeframe] = useState<string>("15m");
  const [loading, setLoading] = useState(false);
  const [flowState, setFlowState] = useState<"IDLE" | "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED">("IDLE");
  const [optionsError, setOptionsError] = useState<string | null>(null);
  const runSeqRef = useRef(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [authRequired, setAuthRequired] = useState(false);
  const [loginRole, setLoginRole] = useState<"owner" | "researcher" | "viewer">("owner");
  const [loginPassword, setLoginPassword] = useState("");

  // Market & Platform State
  const [overview, setOverview] = useState<any>(null);
  const [candles, setCandles] = useState<any>(null);
  const [optionChain, setOptionChain] = useState<any>(null);
  const [agents, setAgents] = useState<any>(null);
  const [decision, setDecision] = useState<any>(null);
  const [news, setNews] = useState<any>(null);
  const [risk, setRisk] = useState<any>(null);
  const [execState, setExecState] = useState<any>(null);
  const [results, setResults] = useState<any>(null);
  const [quantOut, setQuantOut] = useState<any>(null);
  const [b76Out, setB76Out] = useState<any>(null);
  const [histCoverage, setHistCoverage] = useState<any>(null);
  const [histJobs, setHistJobs] = useState<any>(null);
  const [recStatus, setRecStatus] = useState<any>(null);
  const [optColStatus, setOptColStatus] = useState<any>(null);
  const [dailyReport, setDailyReport] = useState<any>(null);
  const [researchJobs, setResearchJobs] = useState<any>(null);
  const [sysOps, setSysOps] = useState<any>(null);
  const [regimeCur, setRegimeCur] = useState<any>(null);
  const [manifestOut, setManifestOut] = useState<any>(null);
  const [shadowOut, setShadowOut] = useState<any>(null);
  const [shadowReady, setShadowReady] = useState<any>(null);
  const [attrOut, setAttrOut] = useState<any>(null);
  const [stratCmp, setStratCmp] = useState<any>(null);
  const [mlEval, setMlEval] = useState<any>(null);

  // Phase 10: Options-Only Trade Ticket & Live Stream State
  const [tradeKind, setTradeKind] = useState<"CE" | "PE">("CE");
  const [tradeSide, setTradeSide] = useState<"BUY" | "SELL">("BUY");
  const [positionEffect, setPositionEffect] = useState<"OPEN_LONG" | "CLOSE_LONG" | "OPEN_SHORT" | "CLOSE_SHORT">("OPEN_LONG");
  const [selectedStrike, setSelectedStrike] = useState<number | null>(null);
  const [lots, setLots] = useState<number>(1);
  const [stopPts, setStopPts] = useState<number>(10);
  const [liveTick, setLiveTick] = useState<LiveTick | null>(null);
  const [streamStatus, setStreamStatus] = useState<string>("RECONNECTING");
  const [ordersData, setOrdersData] = useState<any>(null);
  const [ordersSearch, setOrdersSearch] = useState<string>("");
  const [orderDetail, setOrderDetail] = useState<any>(null);
  const [portfolioData, setPortfolioData] = useState<any>(null);
  const [walletData, setWalletData] = useState<any>(null);
  const [calendarData, setCalendarData] = useState<any>(null);
  const [autoStatus, setAutoStatus] = useState<any>(null);
  // WhatsApp (Baileys) Setup State
  const [waStatus, setWaStatus] = useState<any>(null);
  const [waGroups, setWaGroups] = useState<any[]>([]);
  const [waGroupJid, setWaGroupJid] = useState<string>("");
  const [waReportDate, setWaReportDate] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [waBusy, setWaBusy] = useState(false);

  async function loadWhatsApp() {
    try {
      const st: any = await apiGet("/api/whatsapp/status");
      setWaStatus(st);
      if (st?.config?.target_group_jid) setWaGroupJid(st.config.target_group_jid);
      if (st?.connected) {
        const gr: any = await apiGet("/api/whatsapp/groups").catch(() => ({ groups: [] }));
        setWaGroups(gr?.groups || []);
      }
    } catch (e: any) {
      setError(e?.message || "Failed to load WhatsApp status");
    }
  }

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  // Phase 10: Live authenticated SSE stream from MCX gateway proxy (no secrets in browser)
  useEffect(() => {
    if (authRequired) return;
    let es: EventSource | null = null;
    try {
      setStreamStatus("RECONNECTING");
      es = new EventSource(`/api/stream/market?symbol=${encodeURIComponent(symbol)}&interval_s=3`);
      es.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg?.type === "quote" && typeof msg.ltp === "number" && msg.ltp > 0) {
            setStreamStatus(msg.data_status || "LIVE");
            const tsMs = msg.exchange_timestamp ? Date.parse(msg.exchange_timestamp) : Date.now();
            setLiveTick({
              time_ms: Number.isFinite(tsMs) ? tsMs : Date.now(),
              price: msg.ltp,
              volume: msg.volume ?? null,
              data_status: msg.data_status || "LIVE",
            });
          } else if (msg?.data_status) {
            setStreamStatus(msg.data_status);
          }
        } catch {
          /* ignore malformed event */
        }
      };
      es.onerror = () => {
        setStreamStatus("RECONNECTING");
      };
    } catch {
      setStreamStatus("UNAVAILABLE");
    }
    return () => {
      if (es) es.close();
    };
  }, [symbol, authRequired]);

  async function loadAdminOrders(searchTerm = ordersSearch) {
    try {
      const q = searchTerm.trim() ? `&search=${encodeURIComponent(searchTerm.trim())}` : "";
      const [ord, cal] = await Promise.all([
        apiGet(`/api/orders?limit=50${q}`),
        apiGet("/api/calendar/trades"),
      ]);
      setOrdersData(ord);
      setCalendarData(cal);
    } catch (e: any) {
      setError(e?.message || "Failed to load orders");
    }
  }

  async function loadPortfolio() {
    try {
      const [pf, wl, au] = await Promise.all([
        apiGet("/api/portfolio/summary"),
        apiGet("/api/wallet"),
        apiGet("/api/automation/status"),
      ]);
      setPortfolioData(pf);
      setWalletData(wl);
      setAutoStatus(au);
    } catch (e: any) {
      setError(e?.message || "Failed to load portfolio");
    }
  }

  async function refreshAll() {
    setLoading(true);
    setError(null);
    try {
      setOptionsError(null);
      const [ov, cd, oc, ag, dc, nw, rk, ex, rs] = await Promise.all([
        apiGet(`/api/market/overview?symbol=${symbol}`),
        apiGet(`/api/market/candles/${symbol}?timeframe=${timeframe}&limit=100`),
        apiGet<any>(`/api/market/options/${symbol}`).catch((err: any) => {
          setOptionsError(err?.message || "Failed to load option chain");
          return null;
        }),
        apiGet("/api/agents/status"),
        apiGet("/api/decisions/latest"),
        apiGet("/api/news/events"),
        apiGet("/api/risk/status"),
        apiGet("/api/execution/state"),
        apiGet("/api/results/summary"),
      ]);
      setOverview(ov);
      setCandles(cd);
      setOptionChain(oc);
      if (oc?.atm_strike && selectedStrike == null) {
        setSelectedStrike(oc.atm_strike);
      }
      setAgents(ag);
      setDecision(dc);
      setNews(nw);
      setRisk(rk);
      setExecState(ex);
      setResults(rs);
      setAuthRequired(false);
    } catch (e: any) {
      const msg = e?.message || "Failed to load data";
      if (msg.includes("401")) {
        setAuthRequired(true);
        setError(null);
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refreshAll();
  }, [symbol, timeframe]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await apiPost("/api/auth/login", { role: loginRole, password: loginPassword });
      setLoginPassword("");
      setAuthRequired(false);
      await refreshAll();
    } catch (err: any) {
      setError(err?.message || "Invalid credentials");
      setLoading(false);
    }
  }

  async function runAiFlow() {
    const seq = ++runSeqRef.current;
    setLoading(true);
    setFlowState("RUNNING");
    setError(null);
    setNotice(null);
    try {
      const res: any = await apiPost(`/api/research/run?symbol=${symbol}`);
      if (seq !== runSeqRef.current) return;
      await refreshAll();
      if (seq !== runSeqRef.current) return;
      setFlowState("COMPLETED");
      const rid = res?.scan?.run_id || "--";
      const decStr = res?.decision?.decision || "NO_TRADE";
      const rskStr = res?.risk_status || res?.risk?.verdict || "NOT_EVALUATED";
      setNotice(`Run ${rid}: Decision = ${decStr} | Risk = ${rskStr}`);
    } catch (e: any) {
      if (seq !== runSeqRef.current) return;
      setFlowState("FAILED");
      setError(e?.message || "AI flow failed");
      setLoading(false);
    }
  }

  async function placePaperTrade() {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      if (selectedStrike == null) {
        throw new Error("Select a valid CE or PE option strike before submitting an order.");
      }
      const body: any = {
        instrument: symbol,
        asset_class: "option",
        option_type: tradeKind,
        strike_inr: selectedStrike,
        expiry: optionChain?.expiry || undefined,
        security_id: selectedLeg?.security_id || undefined,
        trading_symbol: selectedLeg?.trading_symbol || undefined,
        side: tradeSide,
        position_effect: positionEffect,
        lots,
        order_type: "LIMIT",
        limit_price: selectedLeg?.ltp || undefined,
      };
      const res: any = await apiPost("/api/execution/paper-order", body);
      await refreshAll();
      setNotice(
        `Paper Order ${res.status}: ${res.side} · ${res.option_type === "CE" ? "CALL (CE)" : "PUT (PE)"} ${res.lots} lot(s) of ${res.trading_symbol || res.canonical_symbol} (${res.position_effect || positionEffect}) @ ₹${res.average_fill_price ?? res.limit_price}`
      );
    } catch (e: any) {
      setError(e?.message || "Order failed");
      setLoading(false);
    }
  }

  async function toggleKillSwitch() {
    await apiPost(`/api/risk/kill-switch?enabled=${!risk?.kill_switch_enabled}`);
    await refreshAll();
  }

  async function runQuantSuite() {
    setLoading(true);
    try {
      const [bt, b76] = await Promise.all([
        apiPost(`/api/quant/backtest?symbol=${symbol}`),
        apiPost(`/api/quant/black76?futures_price=${overview?.quote?.data?.ltp || 7146}&strike=${selectedStrike || 7150}&days_to_expiry=6&volatility=0.33&option_type=CE`),
      ]);
      setQuantOut(bt);
      setB76Out(b76);
    } catch (e: any) {
      setError(e?.message);
    } finally {
      setLoading(false);
    }
  }

  if (authRequired) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4" style={{ background: "var(--bg-app)" }}>
        <form onSubmit={handleLogin} className="w-full max-w-sm p-6 rounded-lg border space-y-4" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
          <img src="https://stillworks.in/assets/logo-dark-TbW-FNmg.webp" alt="StillWorks" className="h-7" />
          <div>
            <h1 className="text-base font-semibold">StillWorks AI Trading Terminal</h1>
            <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>Sign in to connect to MCX Crude Oil Research &amp; Paper Trading.</p>
          </div>
          {error && <div className="p-2.5 rounded border border-rose-500/50 bg-rose-500/10 text-xs text-rose-400 mono">{error}</div>}
          <div className="space-y-1">
            <label className="text-xs" style={{ color: "var(--text-secondary)" }}>Role</label>
            <select value={loginRole} onChange={(e) => setLoginRole(e.target.value as any)} className="w-full rounded px-3 py-2 text-xs mono border" style={{ background: "var(--bg-app)", borderColor: "var(--border)" }}>
              <option value="owner">owner</option>
              <option value="researcher">researcher</option>
              <option value="viewer">viewer</option>
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-xs" style={{ color: "var(--text-secondary)" }}>Password</label>
            <input type="password" required value={loginPassword} onChange={(e) => setLoginPassword(e.target.value)} placeholder="Enter password" className="w-full rounded px-3 py-2 text-xs mono border" style={{ background: "var(--bg-app)", borderColor: "var(--border)" }} />
          </div>
          <button type="submit" disabled={loading} className="w-full py-2 rounded text-xs font-semibold text-white" style={{ background: "var(--accent)" }}>
            {loading ? "Unlocking..." : "Unlock Terminal"}
          </button>
        </form>
      </div>
    );
  }

  const quote = overview?.quote;
  const candleList = candles?.candles || [];
  const lastBar = candleList.length ? candleList[candleList.length - 1] : null;
  const strikes = Array.from(new Set((optionChain?.legs || []).map((l: any) => l.strike_inr))).sort((a: any, b: any) => a - b) as number[];
  const effectiveStrike = selectedStrike ?? (optionChain?.atm_strike ?? (strikes[0] ?? null));
  const selectedLeg = effectiveStrike != null
    ? (optionChain?.legs || []).find((l: any) => l.strike_inr === effectiveStrike && l.option_type === tradeKind)
    : null;

  const activePrice = selectedLeg?.ltp;
  const targetPts = stopPts * 3;
  const maxDailyLoss = risk?.max_daily_loss_inr ?? 1000;
  const barrelSize = symbol === "CRUDEOIL" ? 100 : 10;
  const suggestedLots = Math.max(1, Math.floor(maxDailyLoss / (Math.max(stopPts, 1) * barrelSize)));
  const tradeLabel = `${tradeSide} · ${symbol} ${effectiveStrike ?? "--"} ${tradeKind === "CE" ? "CALL (CE)" : "PUT (PE)"}`;
  const tfSeconds = timeframe === "1m" ? 60 : timeframe === "3m" ? 180 : timeframe === "5m" ? 300 : timeframe === "10m" ? 600 : timeframe === "30m" ? 1800 : timeframe === "1h" ? 3600 : timeframe === "1d" ? 86400 : 900;

  const latestRisk = risk?.decisions?.[0];
  const latestDec = decision?.decision;
  const latestEns = agents?.latest_ensemble;

  return (
    <div className="min-h-screen flex flex-col" style={{ background: "var(--bg-app)", color: "var(--text-primary)" }}>
      {/* TradingView-style Top Toolbar (matching mcx.stillworks.in) */}
      <header className="min-h-[52px] px-2.5 sm:px-3.5 py-1.5 border-b flex items-center justify-between gap-2 sticky top-0 z-40" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
        <div className="flex items-center gap-2 min-w-0 overflow-x-auto">
          <div className="flex items-center gap-2 pr-2 border-r shrink-0" style={{ borderColor: "var(--border)" }}>
            <img src="https://stillworks.in/assets/logo-dark-TbW-FNmg.webp" alt="StillWorks" className="h-5 sm:h-6" />
            <span className="hidden sm:inline-block text-[10px] font-bold px-1.5 py-0.5 rounded border" style={{ background: "var(--bg-hover)", borderColor: "var(--border)", color: "var(--text-secondary)" }}>MCX INR</span>
          </div>

          <div className="inline-flex shrink-0 rounded-md p-0.5 border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
            {(["CRUDEOIL", "CRUDEOILM"] as const).map((s) => (
              <button key={s} onClick={() => setSymbol(s)} className="px-2 sm:px-2.5 py-1 rounded text-[10px] sm:text-[11px] font-semibold whitespace-nowrap transition-colors" style={symbol === s ? { background: "var(--accent)", color: "#fff" } : { color: "var(--text-secondary)" }}>
                {s}
              </button>
            ))}
          </div>

          <div className="hidden md:inline-flex rounded-md p-0.5 border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
            {["1m", "5m", "15m", "30m", "1h", "1d"].map((tf) => (
              <button key={tf} onClick={() => setTimeframe(tf)} className="px-2 py-1 rounded text-[11px] font-semibold" style={timeframe === tf ? { background: "var(--bg-hover)", color: "var(--text-primary)" } : { color: "var(--text-secondary)" }}>
                {tf}
              </button>
            ))}
          </div>
        </div>

        <nav className="hidden lg:inline-flex rounded-md p-0.5 border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
          {[
            { id: "terminal", label: "Live Market" },
            { id: "options", label: "Option Chain" },
            { id: "orders", label: "Orders" },
            { id: "portfolio", label: "Portfolio & Wallet" },
            { id: "agents", label: "AI Decisions" },
            { id: "risk", label: "Risk & Automation" },
            { id: "quant", label: "Quant Lab" },
            { id: "research_lab", label: "Research Lab" },
            { id: "whatsapp", label: "WhatsApp" },
          ].map((t) => (
            <button
              key={t.id}
              onClick={() => {
                setView(t.id as ViewId);
                if (t.id === "orders") void loadAdminOrders();
                if (t.id === "portfolio") void loadPortfolio();
                if (t.id === "whatsapp") void loadWhatsApp();
              }}
              className="px-2.5 py-1 rounded text-xs font-semibold whitespace-nowrap"
              style={view === t.id ? { background: "var(--accent)", color: "#fff" } : { color: "var(--text-secondary)" }}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div className="flex items-center gap-2">
          <StatusBadge status={quote?.data_status || "UNAVAILABLE"} />
          <StatusBadge status={overview?.trading_mode || "PAPER"} />
          <button onClick={() => setTheme(theme === "dark" ? "light" : "dark")} className="px-2.5 py-1 rounded text-xs border" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
            {theme === "dark" ? "Light" : "Dark"}
          </button>
        </div>
      </header>

      {/* Mobile Nav */}
      <div className="lg:hidden flex gap-1 p-2 border-b overflow-x-auto" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
        {[
          { id: "terminal", label: "Live Market" },
          { id: "options", label: "Options" },
          { id: "orders", label: "Orders" },
          { id: "portfolio", label: "Portfolio" },
          { id: "agents", label: "AI Decisions" },
          { id: "risk", label: "Risk" },
          { id: "quant", label: "Quant" },
          { id: "research_lab", label: "Research Lab" },
          { id: "whatsapp", label: "WhatsApp" },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => {
              setView(t.id as ViewId);
              if (t.id === "orders") void loadAdminOrders();
              if (t.id === "portfolio") void loadPortfolio();
              if (t.id === "whatsapp") void loadWhatsApp();
            }}
            className="px-2.5 py-1 rounded text-xs font-semibold whitespace-nowrap"
            style={view === t.id ? { background: "var(--accent)", color: "#fff" } : { color: "var(--text-secondary)" }}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Banners */}
      {error && <div className="mx-3 mt-3 p-2.5 rounded border border-rose-500/40 bg-rose-500/10 text-xs text-rose-300 mono">{error}</div>}
      {notice && <div className="mx-3 mt-3 p-2.5 rounded border border-emerald-500/40 bg-emerald-500/10 text-xs text-emerald-300 mono">{notice}</div>}

      {/* MAIN WORKSPACE */}
      <main className="flex-1 p-3 space-y-3">
        {view === "terminal" && (
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-3">
            {/* LEFT: CHART + 5-STEP TRADE FLOW */}
            <div className="xl:col-span-8 space-y-3">
              <div className="rounded-lg border overflow-hidden" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="px-3.5 py-2.5 border-b flex flex-wrap items-center justify-between gap-2" style={{ borderColor: "var(--border)" }}>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-sm">{symbol}</span>
                    <span className="text-[10px] font-bold px-1.5 py-0.5 rounded" style={{ background: "var(--bg-hover)", color: "var(--text-secondary)" }}>FUTCOM</span>
                    <span className="text-xs mono" style={{ color: "var(--text-secondary)" }}>{quote?.contract?.canonical_symbol || "Loading..."}</span>
                  </div>
                  <div className="flex gap-3 text-xs mono" style={{ color: "var(--text-secondary)" }}>
                    <span>O <b style={{ color: "var(--text-primary)" }}>{lastBar?.open ?? "--"}</b></span>
                    <span>H <b style={{ color: "var(--text-primary)" }}>{lastBar?.high ?? "--"}</b></span>
                    <span>L <b style={{ color: "var(--text-primary)" }}>{lastBar?.low ?? "--"}</b></span>
                    <span>C <b style={{ color: "var(--text-primary)" }}>{lastBar?.close ?? "--"}</b></span>
                    <span>Vol <b style={{ color: "var(--text-primary)" }}>{lastBar?.volume ?? "--"}</b></span>
                  </div>
                </div>

                <CandleChart candles={candleList} liveTick={liveTick} timeframeSeconds={tfSeconds} theme={theme} chartKey={`${symbol}-${timeframe}`} />

                <div className="px-3.5 py-2 border-t flex flex-wrap justify-between gap-2 text-[11px] mono" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                  <span>Source: MCX Gateway ({quote?.provider || "angelone"}) · Stream: <b style={{ color: streamStatus === "LIVE" ? "#10b981" : "#f59e0b" }}>{streamStatus}</b></span>
                  <span>Exchange Time: {quote?.timestamp_ist || "--"} · OPTIONS-ONLY EXECUTION</span>
                </div>
              </div>

              {/* CLEAR 5-STEP TRADE PIPELINE FLOW */}
              <div className="rounded-lg border p-3.5 space-y-2.5" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Live AI &amp; Risk Trade Flow</h2>
                    <div className="text-[11px] mono" style={{ color: "var(--text-secondary)" }}>
                      Run: {decision?.scan?.run_id || "--"} · State: {decision?.scan?.execution_status || flowState} · Market: {decision?.scan?.market_snapshot_id || "--"} · News: {decision?.scan?.news_snapshot_id || "--"}
                    </div>
                    {decision?.scan?.stage_statuses && (
                      <div className="flex flex-wrap gap-1.5 mt-1">
                        {Object.entries(decision.scan.stage_statuses).map(([k, v]: any) => (
                          <span key={k} className="text-[10px] mono px-1.5 py-0.5 rounded border" style={{ borderColor: v?.status === "FAILED" ? "var(--down)" : "var(--border)", color: v?.status === "FAILED" ? "var(--down)" : "var(--text-secondary)" }}>
                            {k}: {v?.status}{v?.error ? ` (${v.error})` : ""}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                  <button onClick={runAiFlow} disabled={loading} className="px-3 py-1 rounded text-xs font-semibold text-white" style={{ background: "var(--accent)" }}>
                    {loading ? "Running..." : "1-Click Run AI Flow"}
                  </button>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-5 gap-2 text-xs">
                  <div className="p-2.5 rounded border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                    <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>1. MARKET FEED</div>
                    <div className="mt-1"><StatusBadge status={quote?.data_status || "UNAVAILABLE"} /></div>
                    <div className="mt-1 mono text-[11px]">LTP ₹{quote?.data?.ltp ?? "--"}</div>
                  </div>
                  <div className="p-2.5 rounded border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                    <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>2. 20 QUANT AGENTS</div>
                    <div className="mt-1"><StatusBadge status={latestEns?.consensus_direction || "NOT_RUN"} /></div>
                    <div className="mt-1 mono text-[11px]">{latestEns ? `${latestEns.supporting_count} Bull / ${latestEns.contradicting_count} Bear` : "Click Run AI Flow"}</div>
                  </div>
                  <div className="p-2.5 rounded border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                    <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>3. {(latestDec?.llm?.provider || "DEEPSEEK").toUpperCase()} VETO</div>
                    <div className="mt-1"><StatusBadge status={latestDec?.decision || "NOT_RUN"} /></div>
                    <div className="mt-1 text-[11px] truncate">{latestDec?.fallback_reason || latestDec?.thesis_summary || "Explainer + Veto"}</div>
                  </div>
                  <div className="p-2.5 rounded border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                    <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>4. 4-RULE RISK GATE</div>
                    <div className="mt-1"><StatusBadge status={decision?.scan?.risk_status || (latestDec?.decision === "NO_TRADE" ? "NOT_EVALUATED" : (latestRisk?.verdict || "NOT_EVALUATED"))} /></div>
                    <div className="mt-1 text-[11px] truncate">{latestDec?.decision === "NO_TRADE" ? "Skipped (NO_TRADE)" : (latestRisk?.reason || "50% Cap / 2% Day / 1:3")}</div>
                  </div>
                  <div className="p-2.5 rounded border" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                    <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>5. PAPER EXECUTION</div>
                    <div className="mt-1"><StatusBadge status={execState?.orders?.[0]?.status || "READY"} /></div>
                    <div className="mt-1 mono text-[11px] truncate">{execState?.orders?.[0] ? `${execState.orders[0].side} ${execState.orders[0].lots}L @ ₹${execState.orders[0].average_fill_price}` : "Simulated Broker"}</div>
                  </div>
                </div>
                {latestDec && (
                  <div className="p-3 rounded border text-xs space-y-1.5" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                    <div className="flex items-center justify-between">
                      <span className="font-bold">
                        {latestDec.decision === "NO_TRADE"
                          ? `Plain-English Summary: No trade taken on ${symbol} right now`
                          : `Plain-English Summary: ${latestDec.decision} ${symbol} (${latestRisk?.sizing?.lots ?? 1} lot)`}
                      </span>
                      <span className="text-[11px] mono" style={{ color: "var(--text-secondary)" }}>
                        {latestDec.created_at ? new Date(latestDec.created_at).toLocaleTimeString() : ""}
                      </span>
                    </div>
                    <p className="leading-relaxed" style={{ color: "var(--text-primary)" }}>
                      {(() => {
                        const bull = latestEns?.supporting_count ?? 0;
                        const bear = latestEns?.contradicting_count ?? 0;
                        const neut = latestEns?.neutral_count ?? 0;
                        const abs = latestEns?.abstained_count ?? 0;
                        const regime = (decision?.packet?.market_regime || "unknown").replace(/_/g, " ");
                        const agreePct = Math.round(((decision?.packet?.agreement_ratio ?? 0) as number) * 100);
                        const topHeadline = news?.events?.[0]?.headline;
                        const riskLine = latestRisk?.verdict === "PASS"
                          ? `Your Risk Gate is green (1 lot allowed within your ₹${risk?.max_daily_loss_inr ?? 1000} daily loss limit).`
                          : `Risk Gate blocked the trade (${latestRisk?.reason || "safety rule"}).`;
                        const whyLine = latestDec.decision === "NO_TRADE"
                          ? (latestDec.fallback_reason
                              ? `Why no trade: ${latestDec.fallback_reason.replace(/_/g, " ")}.`
                              : `Why no trade: Only ${bull} bullish vs ${bear} bearish signals (${neut} neutral${abs ? `, ${abs} abstained` : ""}) in a "${regime}" market (${agreePct}% agreement). Conviction is too weak, so the AI stayed flat to avoid chop.`)
                          : `Reason: ${latestDec.thesis_summary || `Strong ${latestDec.decision} consensus (${bull} bullish vs ${bear} bearish, ${agreePct}% agreement).`}`;
                        return `${whyLine} ${topHeadline ? `Top news watched: "${topHeadline}". ` : ""}${riskLine}`;
                      })()}
                    </p>
                  </div>
                )}
              </div>
            </div>

            {/* RIGHT SIDEBAR: LIVE QUOTE + SIMPLE TRADE TICKET + OPEN POSITIONS */}
            <div className="xl:col-span-4 space-y-3">
              {/* Live Quote */}
              <div className="rounded-lg border p-3.5 space-y-2.5" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Live Quote</span>
                  <StatusBadge status={quote?.data_status || "UNAVAILABLE"} />
                </div>
                <div className="flex items-baseline justify-between">
                  <span className="text-2xl font-bold mono">₹{quote?.data?.ltp ?? "--"}</span>
                  <span className="text-xs mono" style={{ color: "var(--text-secondary)" }}>Bid {quote?.data?.bid ?? "--"} / Ask {quote?.data?.ask ?? "--"}</span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs mono pt-1 border-t" style={{ borderColor: "var(--border)" }}>
                  <div><span style={{ color: "var(--text-secondary)" }}>High/Low: </span>{quote?.data?.high ?? "--"} / {quote?.data?.low ?? "--"}</div>
                  <div><span style={{ color: "var(--text-secondary)" }}>Vol/OI: </span>{quote?.data?.volume ?? "--"} / {quote?.data?.open_interest ?? "--"}</div>
                  <div><span style={{ color: "var(--text-secondary)" }}>Expiry: </span>{quote?.contract?.expiry_date ?? "--"}</div>
                  <div><span style={{ color: "var(--text-secondary)" }}>Lot Size: </span>{barrelSize} BBL</div>
                </div>
              </div>

              {/* SIMPLE TRADE TICKET (FUTURES / CALL CE / PUT PE) */}
              <div className="rounded-lg border p-3.5 space-y-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Paper Trade Ticket</span>
                  <span className="text-[11px] mono" style={{ color: "var(--text-secondary)" }}>Cash: ₹{execState?.funds?.available_cash_inr?.toLocaleString("en-IN") ?? "--"}</span>
                </div>

                {/* OPTIONS-ONLY: CALL (CE) vs PUT (PE) — FUTURES DISABLED */}
                <div className="text-[10px] font-bold uppercase px-2 py-1 rounded border" style={{ borderColor: "rgba(59,130,246,0.4)", color: "#60a5fa", background: "rgba(59,130,246,0.08)" }}>
                  Options-Only Trading · Futures Disabled
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  {[
                    { id: "CE", label: "CALL (CE)" },
                    { id: "PE", label: "PUT (PE)" },
                  ].map((k) => (
                    <button key={k.id} onClick={() => setTradeKind(k.id as "CE" | "PE")} className="py-1.5 rounded text-xs font-bold border" style={tradeKind === k.id ? { background: "var(--accent)", borderColor: "var(--accent)", color: "#fff" } : { background: "var(--bg-panel-alt)", borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                      {k.label}
                    </button>
                  ))}
                </div>

                {/* Strike Picker (Option CE / PE) */}
                <div className="space-y-1">
                  <label className="text-xs" style={{ color: "var(--text-secondary)" }}>Option Strike (INR) · Expiry {optionChain?.expiry || "--"}</label>
                  <select value={effectiveStrike ?? ""} onChange={(e) => setSelectedStrike(Number(e.target.value))} className="w-full rounded px-2.5 py-1.5 text-xs mono border" style={{ background: "var(--bg-app)", borderColor: "var(--border)" }}>
                    {strikes.length === 0 && <option value="">No active option strikes loaded</option>}
                    {strikes.map((st) => (
                      <option key={st} value={st}>{st} {tradeKind === "CE" ? "CALL (CE)" : "PUT (PE)"}</option>
                    ))}
                  </select>
                  {selectedLeg && (
                    <div className="text-[11px] mono flex flex-wrap justify-between gap-1" style={{ color: "var(--text-secondary)" }}>
                      <span>ID: {selectedLeg.security_id || "--"} · LTP: ₹{selectedLeg.ltp ?? "--"}</span>
                      <span>Delta: {selectedLeg.delta ?? "--"} | IV: {selectedLeg.iv ? `${selectedLeg.iv}%` : "--"}</span>
                    </div>
                  )}
                </div>

                {/* BUY vs SELL (explicit Position Effect) */}
                <div className="grid grid-cols-2 gap-2">
                  <button
                    onClick={() => { setTradeSide("BUY"); setPositionEffect("OPEN_LONG"); }}
                    className="py-2 rounded text-xs font-bold border"
                    style={tradeSide === "BUY" ? { background: "var(--up)", borderColor: "var(--up)", color: "#fff" } : { background: "var(--bg-panel-alt)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
                  >
                    BUY · {tradeKind === "CE" ? "CALL (CE)" : "PUT (PE)"}
                  </button>
                  <button
                    onClick={() => { setTradeSide("SELL"); setPositionEffect("CLOSE_LONG"); }}
                    className="py-2 rounded text-xs font-bold border"
                    style={tradeSide === "SELL" ? { background: "var(--down)", borderColor: "var(--down)", color: "#fff" } : { background: "var(--bg-panel-alt)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
                  >
                    SELL · {tradeKind === "CE" ? "CALL (CE)" : "PUT (PE)"}
                  </button>
                </div>
                <div className="text-[10px] mono" style={{ color: "var(--text-secondary)" }}>
                  Effect: <b>{positionEffect}</b> {positionEffect === "CLOSE_LONG" ? "(reduce-only)" : positionEffect === "OPEN_SHORT" ? "(blocked unless defined-risk)" : "(long option)"}
                </div>

                {/* Lots & Stop Loss (4-Rule Sizing) */}
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="text-[11px]" style={{ color: "var(--text-secondary)" }}>Lots (Rule 03 Rec: {suggestedLots})</label>
                    <input type="number" min={1} max={50} value={lots} onChange={(e) => setLots(Math.max(1, Number(e.target.value)))} className="w-full mt-1 rounded px-2.5 py-1.5 text-xs mono border" style={{ background: "var(--bg-app)", borderColor: "var(--border)" }} />
                  </div>
                  <div>
                    <label className="text-[11px]" style={{ color: "var(--text-secondary)" }}>Stop Loss (Pts) · 1:3 Target</label>
                    <input type="number" min={1} max={500} value={stopPts} onChange={(e) => setStopPts(Math.max(1, Number(e.target.value)))} className="w-full mt-1 rounded px-2.5 py-1.5 text-xs mono border" style={{ background: "var(--bg-app)", borderColor: "var(--border)" }} />
                  </div>
                </div>

                {/* Plain-English Order Summary */}
                <div className="p-2.5 rounded border text-xs space-y-1" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                  <div className="font-semibold">
                    {tradeSide} {lots} Lot(s) · {tradeLabel}
                  </div>
                  <div className="mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                    Entry: ₹{activePrice ?? "--"} | SL: {stopPts} pts | Target: {targetPts} pts (1:3)
                  </div>
                </div>

                <button onClick={placePaperTrade} disabled={loading || effectiveStrike == null} className="w-full py-2.5 rounded text-xs font-bold text-white" style={{ background: tradeSide === "BUY" ? "var(--up)" : "var(--down)" }}>
                  {loading ? "Placing..." : `Place Paper ${tradeSide} · ${tradeKind === "CE" ? "CALL (CE)" : "PUT (PE)"}`}
                </button>
              </div>

              {/* Open Paper Positions */}
              <div className="rounded-lg border p-3.5 space-y-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <h2 className="text-xs font-bold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Open Paper Positions</h2>
                {(execState?.positions || []).length === 0 ? (
                  <p className="text-xs" style={{ color: "var(--text-secondary)" }}>No open paper positions yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {execState.positions.map((p: any) => (
                      <div key={p.position_id} className="p-2 rounded border flex items-center justify-between text-xs mono" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                        <div>
                          <div className="font-semibold">{p.canonical_symbol}</div>
                          <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>{p.side} · {p.lots} Lot(s)</div>
                        </div>
                        <div className="text-right">
                          <div>₹{p.entry_average_price}</div>
                          <StatusBadge status={p.side} />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* OPTION CHAIN & GREEKS (Click any CE/PE to trade!) */}
        {view === "options" && (
          <div className="rounded-lg border p-4 space-y-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-bold">MCX Crude Oil Option Chain &amp; Black-76 Greeks</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>Click "Trade CE" or "Trade PE" on any strike to load it into the Paper Trade Ticket.</p>
              </div>
              <span className="text-xs mono">
                Status: {optionChain?.data_status || "UNAVAILABLE"} | Expiry: {optionChain?.expiry || "--"} | ATM: {optionChain?.atm_strike || "--"} | PCR: {optionChain?.pcr ?? "--"}
              </span>
            </div>
            {optionsError && (
              <div className="p-3 rounded border text-xs mono" style={{ borderColor: "var(--down)", color: "var(--down)" }}>
                Option Chain API Error: {optionsError}
              </div>
            )}
            {!optionsError && strikes.length === 0 ? (
              <div className="p-6 rounded border text-center text-xs space-y-1" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                <div className="font-bold">No option contracts available for {symbol}</div>
                <div>Expiry: {optionChain?.expiry || "--"} · Upstream status: {optionChain?.data_status || "UNAVAILABLE"}</div>
              </div>
            ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[11px] mono">
                <thead className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                  <tr>
                    <th className="py-2 text-left">CE</th>
                    <th className="py-2 text-right">CE OI</th>
                    <th className="py-2 text-right">CE IV</th>
                    <th className="py-2 text-right">CE Δ / Γ / Θ / ν</th>
                    <th className="py-2 text-right">CE Bid/Ask</th>
                    <th className="py-2 text-right">CE LTP</th>
                    <th className="py-2 text-center px-2">STRIKE</th>
                    <th className="py-2 text-right">PE LTP</th>
                    <th className="py-2 text-right">PE Bid/Ask</th>
                    <th className="py-2 text-right">PE Δ / Γ / Θ / ν</th>
                    <th className="py-2 text-right">PE IV</th>
                    <th className="py-2 text-right">PE OI</th>
                    <th className="py-2 text-right">PE</th>
                  </tr>
                </thead>
                <tbody>
                  {strikes.map((st) => {
                    const ce = (optionChain?.legs || []).find((l: any) => l.strike_inr === st && l.option_type === "CE");
                    const pe = (optionChain?.legs || []).find((l: any) => l.strike_inr === st && l.option_type === "PE");
                    const isAtm = st === optionChain?.atm_strike;
                    return (
                      <tr key={st} className="border-b" style={{ borderColor: "var(--border)", background: isAtm ? "rgba(41,98,255,0.12)" : "transparent" }}>
                        <td className="py-1.5">
                          <button onClick={() => { setTradeKind("CE"); setSelectedStrike(st); setView("terminal"); }} className="px-2 py-0.5 rounded text-[10px] font-bold text-white" style={{ background: "var(--up)" }}>
                            Trade CE
                          </button>
                        </td>
                        <td className="py-1.5 text-right">{ce?.open_interest ?? "--"}</td>
                        <td className="py-1.5 text-right">{ce?.iv != null ? `${ce.iv}%` : "--"}</td>
                        <td className="py-1.5 text-right">{ce?.delta ?? "--"} / {ce?.gamma ?? "--"} / {ce?.theta_per_day ?? "--"} / {ce?.vega ?? "--"}</td>
                        <td className="py-1.5 text-right">{ce?.bid ?? "--"}/{ce?.ask ?? "--"}</td>
                        <td className="py-1.5 text-right font-semibold">{ce?.ltp ?? "--"}</td>
                        <td className="py-1.5 text-center font-bold px-2">{st}</td>
                        <td className="py-1.5 text-right font-semibold">{pe?.ltp ?? "--"}</td>
                        <td className="py-1.5 text-right">{pe?.bid ?? "--"}/{pe?.ask ?? "--"}</td>
                        <td className="py-1.5 text-right">{pe?.delta ?? "--"} / {pe?.gamma ?? "--"} / {pe?.theta_per_day ?? "--"} / {pe?.vega ?? "--"}</td>
                        <td className="py-1.5 text-right">{pe?.iv != null ? `${pe.iv}%` : "--"}</td>
                        <td className="py-1.5 text-right">{pe?.open_interest ?? "--"}</td>
                        <td className="py-1.5 text-right">
                          <button onClick={() => { setTradeKind("PE"); setSelectedStrike(st); setView("terminal"); }} className="px-2 py-0.5 rounded text-[10px] font-bold text-white" style={{ background: "var(--down)" }}>
                            Trade PE
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            )}
          </div>
        )}

        {/* AI AGENTS & FLOW */}
        {view === "agents" && (
          <div className="space-y-3">
            <div className="rounded-lg border p-4 flex flex-wrap items-center justify-between gap-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div>
                <h2 className="text-sm font-bold">20 Deterministic Quant Agents + DeepSeek Explainer/Veto</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                  {latestEns
                    ? `Bullish: ${latestEns.supporting_count} · Bearish: ${latestEns.contradicting_count} · Neutral: ${latestEns.neutral_count} · Abstained: ${latestEns.abstained_count} / ${latestEns.total_agents || 20} | Weighted Bull: ${latestEns.weighted_bullish_score ?? 0} vs Bear: ${latestEns.weighted_bearish_score ?? 0} | Score: ${latestEns.consensus_score} (Min ±${latestEns.min_threshold ?? 0.05})`
                    : "Quant ensemble calls direction; DeepSeek explains or vetoes to NO_TRADE."}
                </p>
              </div>
              <button onClick={runAiFlow} className="px-3 py-1.5 rounded text-xs font-bold text-white" style={{ background: "var(--accent)" }}>Run AI Flow</button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2.5">
              {(agents?.specs || []).map((spec: any) => {
                const out = (agents?.latest_outputs || []).find((o: any) => o.agent_id === spec.agent_id);
                return (
                  <div key={spec.agent_id} className="p-3 rounded-lg border text-xs space-y-1" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                    <div className="flex items-center justify-between">
                      <span className="font-bold">{spec.name}</span>
                      <StatusBadge status={out?.signal?.direction || out?.status || "IDLE"} />
                    </div>
                    <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>{out?.signal?.model_metadata?.rationale || out?.abstain_reason || "Run AI Flow to evaluate"}</div>
                  </div>
                );
              })}
            </div>
            <div className="rounded-lg border p-4 space-y-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <h3 className="text-xs font-bold uppercase" style={{ color: "var(--text-secondary)" }}>Verified News Risk Context</h3>
              {(news?.events || []).map((ev: any) => (
                <div key={ev.event_id} className="p-2.5 rounded border text-xs flex flex-wrap items-center justify-between gap-2" style={{ background: "var(--bg-panel-alt)", borderColor: "var(--border)" }}>
                  <div className="space-y-0.5">
                    <div>
                      {ev.evidence?.[0]?.source_url ? (
                        <a href={ev.evidence[0].source_url} target="_blank" rel="noreferrer" className="underline">{ev.headline}</a>
                      ) : (
                        ev.headline
                      )}
                    </div>
                    <div className="text-[11px] mono" style={{ color: "var(--text-secondary)" }}>
                      Category: {ev.category} · Sources: {ev.independent_source_count ?? 1} · Relevance: {(ev.commodities || []).length ? ev.commodities.join(",") : "UNRELATED"}
                    </div>
                  </div>
                  <StatusBadge status={ev.verification_status} />
                </div>
              ))}
            </div>
          </div>
        )}

        {/* RISK & LEDGER */}
        {view === "risk" && (
          <div className="space-y-3">
            <div className="rounded-lg border p-4 flex items-center justify-between" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div>
                <h2 className="text-sm font-bold">4-Rule Capital Shield &amp; Paper Order Ledger</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>50% Active / 50% Locked Backup · 2% Max Daily Loss (Screen Off) · Daily Loss ÷ Stop Pts · 1:3 Min R:R</p>
              </div>
              <button onClick={toggleKillSwitch} className="px-3 py-1.5 rounded text-xs font-bold text-white" style={{ background: risk?.kill_switch_enabled ? "var(--up)" : "var(--down)" }}>
                {risk?.kill_switch_enabled ? "Clear Kill Switch" : "Engage Kill Switch"}
              </button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs mono">
              <div className="p-3.5 rounded-lg border" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div style={{ color: "var(--text-secondary)" }}>RULE 01 · HALF CAPITAL</div>
                <div className="mt-1 font-bold text-emerald-400">Active: ₹{risk?.active_trading_capital_inr?.toLocaleString("en-IN") ?? "--"}</div>
                <div className="text-indigo-400">Locked Backup: ₹{risk?.locked_backup_capital_inr?.toLocaleString("en-IN") ?? "--"}</div>
              </div>
              <div className="p-3.5 rounded-lg border" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div style={{ color: "var(--text-secondary)" }}>RULE 02 · 2% DAILY LOSS</div>
                <div className="mt-1 font-bold text-amber-400">Limit: ₹{risk?.max_daily_loss_inr?.toLocaleString("en-IN") ?? "--"}</div>
                <div className="mt-1"><StatusBadge status={risk?.screen_off_active ? "SCREEN_OFF" : "WITHIN_LIMIT"} /></div>
              </div>
              <div className="p-3.5 rounded-lg border" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div style={{ color: "var(--text-secondary)" }}>RULE 03 · SIZING</div>
                <div className="mt-1 font-bold">Daily Loss ÷ Stop Pts</div>
                <div style={{ color: "var(--text-secondary)" }}>Rec: {suggestedLots} lot(s) @ {stopPts}pt SL</div>
              </div>
              <div className="p-3.5 rounded-lg border" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div style={{ color: "var(--text-secondary)" }}>RULE 04 · RISK:REWARD</div>
                <div className="mt-1 font-bold text-cyan-400">Minimum 1 : {risk?.min_reward_risk_ratio ?? 3}</div>
                <div style={{ color: "var(--text-secondary)" }}>Hard-enforced by Risk Gate</div>
              </div>
            </div>
            <div className="rounded-lg border p-4 space-y-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <h3 className="text-xs font-bold uppercase" style={{ color: "var(--text-secondary)" }}>Recent Paper Orders</h3>
              {(execState?.orders || []).length === 0 ? (
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>No paper orders placed yet.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs mono">
                    <thead className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                      <tr>
                        <th className="py-2 text-left">Contract / Option</th>
                        <th className="py-2 text-left">Side</th>
                        <th className="py-2 text-right">Lots</th>
                        <th className="py-2 text-right">Fill Price</th>
                        <th className="py-2 text-right">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {execState.orders.map((o: any) => (
                        <tr key={o.client_order_id} className="border-b" style={{ borderColor: "var(--border)" }}>
                          <td className="py-1.5 font-semibold">{o.canonical_symbol}</td>
                          <td className="py-1.5"><StatusBadge status={o.side} /></td>
                          <td className="py-1.5 text-right">{o.lots}</td>
                          <td className="py-1.5 text-right">₹{o.average_fill_price ?? o.limit_price}</td>
                          <td className="py-1.5 text-right"><StatusBadge status={o.status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* QUANT LAB */}
        {view === "quant" && (
          <div className="space-y-3">
            <div className="rounded-lg border p-4 flex items-center justify-between" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div>
                <h2 className="text-sm font-bold">Quant Lab: Next-Bar Backtest, Time Machine &amp; Black-76</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>Leakage-safe research tools + attribution summary.</p>
              </div>
              <button onClick={runQuantSuite} className="px-3 py-1.5 rounded text-xs font-bold text-white" style={{ background: "var(--accent)" }}>Run Quant Suite</button>
            </div>
            {quantOut && (
              <div className="space-y-3">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs mono">
                  <div className="p-4 rounded-lg border space-y-1" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                    <div style={{ color: "var(--text-secondary)" }}>BACKTEST ({quantOut.backtest.metrics.cost_model_configured ? "COSTED" : "NO COST MODEL"})</div>
                    <div>Trades: {quantOut.backtest.metrics.trade_count}</div>
                    <div>
                      Net PnL: {quantOut.backtest.metrics.cost_model_configured && quantOut.backtest.metrics.metrics?.[0]?.value != null
                        ? `₹${quantOut.backtest.metrics.metrics[0].value}`
                        : "UNAVAILABLE (No cost model)"}
                    </div>
                    {quantOut.backtest.metrics.trade_count === 0 && (
                      <div style={{ color: "var(--down)" }}>No eligible trades found ({(quantOut.backtest.diagnostics?.rejection_reasons || []).join(", ") || "0 signals"})</div>
                    )}
                  </div>
                  <div className="p-4 rounded-lg border space-y-1" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                    <div style={{ color: "var(--text-secondary)" }}>TIME MACHINE (SIMULATED 200 PATHS)</div>
                    <div>Target First: {(quantOut.simulation.target_first_rate * 100).toFixed(1)}%</div>
                    <div>Stop First: {(quantOut.simulation.stop_first_rate * 100).toFixed(1)}%</div>
                    <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>{quantOut.time_machine_assumptions?.limitation || "Simulated bootstrap paths; not a profit guarantee."}</div>
                  </div>
                  <div className="p-4 rounded-lg border space-y-1" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                    <div style={{ color: "var(--text-secondary)" }}>BLACK-76 CE</div>
                    <div>Price: ₹{b76Out?.price ?? "--"}</div>
                    <div>Delta: {b76Out?.delta ?? "--"} | Theta/d: {b76Out?.theta_per_day ?? "--"}</div>
                  </div>
                </div>
                {quantOut.backtest.diagnostics && (
                  <div className="p-3 rounded-lg border text-xs mono" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                    Funnel: {quantOut.backtest.diagnostics.total_bars} total → {quantOut.backtest.diagnostics.valid_bars} valid → {quantOut.backtest.diagnostics.signals_generated} signals → {quantOut.backtest.diagnostics.signals_passing_filters} filtered → {quantOut.backtest.diagnostics.eligible_trades} eligible → {quantOut.backtest.diagnostics.simulated_entries} entries → {quantOut.backtest.diagnostics.completed_trades} completed
                  </div>
                )}
              </div>
            )}
            {results?.ml_calibration && (
              <div className="p-4 rounded-lg border text-xs mono flex flex-wrap gap-6" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div>
                  <div style={{ color: "var(--text-secondary)" }}>ML STATUS ({results.ml_calibration.model_version || "logreg-wf-v1"})</div>
                  <div className="mt-1"><StatusBadge status={results.ml_calibration.model_status || "NO_DEMONSTRATED_EDGE"} /></div>
                </div>
                <div>
                  <div style={{ color: "var(--text-secondary)" }}>WALK-FORWARD ACC / BAL</div>
                  <div className="text-sm font-bold">{(results.ml_calibration.accuracy * 100).toFixed(1)}% / {((results.ml_calibration.balanced_accuracy ?? results.ml_calibration.accuracy) * 100).toFixed(1)}%</div>
                </div>
                <div>
                  <div style={{ color: "var(--text-secondary)" }}>BRIER / LOG LOSS / AUC</div>
                  <div className="text-sm font-bold">{results.ml_calibration.brier_score} / {results.ml_calibration.log_loss ?? "--"} / {results.ml_calibration.roc_auc ?? "--"}</div>
                </div>
                <div>
                  <div style={{ color: "var(--text-secondary)" }}>OOS SAMPLES / BASELINE</div>
                  <div className="text-sm font-bold">{results.ml_calibration.samples} (base {(results.ml_calibration.base_rate * 100).toFixed(1)}%)</div>
                </div>
              </div>
            )}
            <div className="rounded-lg border p-4 text-xs mono space-y-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div className="font-bold">Paper Ledger Summary: {results?.metrics?.trade_count ?? 0} Trades · Cost Model: {results?.metrics?.cost_model_configured ? "Configured" : "Not Configured"}</div>
              <details>
                <summary className="cursor-pointer" style={{ color: "var(--text-secondary)" }}>Collapsible Technical Diagnostics (Raw JSON)</summary>
                <pre className="overflow-x-auto mt-2">{JSON.stringify({ results, quantOut }, null, 2)}</pre>
              </details>
            </div>
          </div>
        )}

        {/* PHASE 4: HISTORICAL INTELLIGENCE & STRATEGY RESEARCH LAB */}
        {view === "research_lab" && (() => {
          const researchTf = ["15m", "1h", "1d"].includes(timeframe) ? timeframe : "15m";
          const activeSecId =
            overview?.quote?.contract?.security_id ||
            overview?.contracts?.find((c: any) => String(c?.symbol || c?.underlying_symbol || "").toUpperCase() === symbol.toUpperCase())?.security_id ||
            overview?.contracts?.find((c: any) => String(c?.canonical_symbol || "").toUpperCase().startsWith(`${symbol.toUpperCase()}@`))?.security_id ||
            "";
          const regimeUrl = `/api/research/regimes/current?instrument=${symbol}&timeframe=${researchTf}${activeSecId ? `&security_id=${encodeURIComponent(activeSecId)}` : ""}`;
          return (
          <div className="space-y-4">
            <div className="rounded-lg border p-4 flex flex-wrap items-center justify-between gap-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div>
                <h2 className="text-sm font-bold">Historical Intelligence &amp; Strategy Research Lab</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                  Backfill MCX history, evaluate 20-agent attribution, compare strategies under mcx-crude-2026-v1 costs, and run ML walk-forward validation.
                  {researchTf !== timeframe ? ` (Research uses ${researchTf} candles; chart is ${timeframe})` : ""}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  onClick={async () => {
                    setLoading(true);
                    try {
                      const [cv, jb, rc, oc, dr, rj, so, rg, mf, sh, sr] = await Promise.all([
                        apiGet("/api/history/coverage"),
                        apiGet("/api/history/jobs"),
                        apiGet("/api/recorder/status"),
                        apiGet("/api/options/collector/status"),
                        apiGet("/api/research/daily-report"),
                        apiGet("/api/research/jobs?limit=15"),
                        apiGet("/api/system/operations"),
                        apiGet(regimeUrl).catch((err: any) => ({
                          error: String(err?.message || "CONTRACT_AMBIGUOUS"),
                        })),
                        apiGet(`/api/research/datasets/${symbol}/${researchTf}/manifest`),
                        apiGet("/api/research/shadow/status"),
                        apiGet("/api/research/shadow/readiness"),
                      ]);
                      setHistCoverage(cv);
                      setHistJobs(jb);
                      setRecStatus(rc);
                      setOptColStatus(oc);
                      setDailyReport(dr);
                      setResearchJobs(rj);
                      setSysOps(so);
                      setRegimeCur(rg);
                      setManifestOut(mf);
                      setShadowOut(sh);
                      setShadowReady(sr);
                    } finally { setLoading(false); }
                  }}
                  className="px-3 py-1.5 rounded text-xs font-bold border"
                  style={{ borderColor: "var(--border)" }}
                >
                  Refresh Lab &amp; Jobs
                </button>
                <button
                  onClick={async () => {
                    setLoading(true);
                    try {
                      await apiPost(`/api/history/backfill?instrument=${symbol}&timeframe=15m&days_back=90`);
                      const [cv, jb, dr] = await Promise.all([
                        apiGet("/api/history/coverage"),
                        apiGet("/api/history/jobs"),
                        apiGet("/api/research/daily-report"),
                      ]);
                      setHistCoverage(cv);
                      setHistJobs(jb);
                      setDailyReport(dr);
                      setNotice(`Backfill completed for ${symbol} 15m`);
                    } catch (e: any) { setError(e?.message || "Backfill failed"); }
                    finally { setLoading(false); }
                  }}
                  className="px-3 py-1.5 rounded text-xs font-bold text-white"
                  style={{ background: "var(--accent)" }}
                >
                  Backfill 90d (15m)
                </button>
                <button
                  onClick={async () => {
                    setLoading(true);
                    try {
                      const j1: any = await apiPost("/api/research/jobs", { job_type: "strategy_compare", instrument: symbol, timeframe: researchTf });
                      const j2: any = await apiPost("/api/research/jobs", { job_type: "ml_evaluate", instrument: symbol, timeframe: researchTf });
                      const [rj, so] = await Promise.all([apiGet("/api/research/jobs?limit=15"), apiGet("/api/system/operations")]);
                      setResearchJobs(rj);
                      setSysOps(so);
                      setNotice(`Queued async jobs (${researchTf}): ${j1.job_id}, ${j2.job_id}${j1.worker_available ? "" : " (waiting for worker)"}`);
                    } catch (e: any) { setError(e?.message || "Failed to enqueue research jobs"); }
                    finally { setLoading(false); }
                  }}
                  className="px-3 py-1.5 rounded text-xs font-bold text-white"
                  style={{ background: "var(--up)" }}
                >
                  Queue Async Compare &amp; ML
                </button>
                <button
                  onClick={async () => {
                    setLoading(true);
                    try {
                      const j1: any = await apiPost("/api/research/jobs", { job_type: "regime_strategy_evaluation", instrument: symbol, timeframe: researchTf });
                      const j2: any = await apiPost("/api/research/jobs", { job_type: "ml_dependence_evaluation", instrument: symbol, timeframe: researchTf });
                      const [rj, so] = await Promise.all([apiGet("/api/research/jobs?limit=15"), apiGet("/api/system/operations")]);
                      setResearchJobs(rj);
                      setSysOps(so);
                      setNotice(`Queued Phase 7 jobs (${researchTf}): ${j1.job_id}, ${j2.job_id}`);
                    } catch (e: any) { setError(e?.message || "Failed to enqueue Phase 7 jobs"); }
                    finally { setLoading(false); }
                  }}
                  className="px-3 py-1.5 rounded text-xs font-bold text-white"
                  style={{ background: "var(--accent)" }}
                >
                  Queue Phase 7 Validation
                </button>
              </div>
            </div>

            {(regimeCur || manifestOut || shadowOut) && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs mono">
                <div className="rounded-lg border p-3 space-y-1" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                  <div className="font-bold">CAUSAL REGIME ({regimeCur?.method_version || "causal-regime-v1"})</div>
                  {regimeCur?.error ? (
                    <div style={{ color: "var(--accent-red, #ef4444)" }}>Fail-closed: {regimeCur.error}</div>
                  ) : (
                    <>
                      <div>Regime: <StatusBadge status={regimeCur?.current?.regime || "UNKNOWN"} /> · Contract: {regimeCur?.canonical_symbol || regimeCur?.security_id || "--"}</div>
                      <div style={{ color: "var(--text-secondary)" }}>Conf: {regimeCur?.current?.confidence ?? "--"} · Bars: {regimeCur?.candles_analysed ?? regimeCur?.bars_analysed ?? 0} · Cutoff (IST): {regimeCur?.current?.timestamp_ist || "--"}</div>
                    </>
                  )}
                </div>
                <div className="rounded-lg border p-3 space-y-1" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                  <div className="font-bold">DATASET MANIFEST</div>
                  <div>{manifestOut?.dataset_version || "--"}</div>
                  <div style={{ color: "var(--text-secondary)" }}>Bars: {manifestOut?.bar_count ?? 0} · Sessions (IST): {manifestOut?.trading_sessions_ist ?? 0} · {manifestOut?.continuous_series_status || "--"}</div>
                </div>
                <div className="rounded-lg border p-3 space-y-1" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                  <div className="font-bold">SHADOW LEDGER (PAPER ONLY · HYPOTHETICAL)</div>
                  <div>Status: <StatusBadge status={shadowReady?.readiness_status || "COLLECTING"} /> · Raw: {shadowOut?.count ?? 0} · Non-Overlap: {shadowReady?.non_overlapping_outcomes ?? 0}</div>
                  <div style={{ color: "var(--text-secondary)" }}>Sessions (IST): {shadowReady?.distinct_sessions_ist ?? 0} · Verified Open: {shadowOut?.legacy_diagnostics?.open_with_verified_contract ?? 0} · Missing ID: {shadowOut?.legacy_diagnostics?.open_missing_contract_id ?? 0} · Unverified ID: {shadowOut?.legacy_diagnostics?.open_unverified_contract_id ?? 0} · Latest: {shadowOut?.decisions?.[0]?.decision_id || "none"} ({shadowOut?.decisions?.[0]?.status || "--"})</div>
                </div>
              </div>
            )}

            {(researchJobs || sysOps) && (
              <div className="rounded-lg border p-4 space-y-2 text-xs mono" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold">RESEARCH JOBS &amp; SYSTEM OPERATIONS</span>
                  {sysOps && (
                    <div style={{ color: "var(--text-secondary)" }}>
                      Worker: <StatusBadge status={sysOps.worker?.worker_available ? "ONLINE" : "WORKER_UNAVAILABLE"} /> · DB: {sysOps.db_dialect} · Disk: {sysOps.disk?.used_pct}% ({sysOps.disk?.alert_level}) · Free: {sysOps.disk?.free_mb}MB
                      {sysOps.shadow_observer && (
                        <> · Observer: {sysOps.shadow_observer.enabled ? "ON" : "OFF"} ({sysOps.shadow_observer.interval_seconds}s · {sysOps.shadow_observer.selected_canonical_symbol || sysOps.shadow_observer.selected_security_id || "unassigned"} · {sysOps.shadow_observer.last_outcome || "IDLE"})</>
                      )}
                    </div>
                  )}
                </div>
                {(researchJobs?.jobs || []).length === 0 ? (
                  <div style={{ color: "var(--text-secondary)" }}>No async research jobs queued yet.</div>
                ) : (
                  <div className="space-y-1">
                    {researchJobs.jobs.slice(0, 8).map((j: any) => (
                      <div key={j.job_id} className="flex flex-wrap items-center justify-between gap-2 border-b py-1" style={{ borderColor: "var(--border)" }}>
                        <span>{j.job_id} · {j.job_type} ({j.instrument} {j.timeframe}) · {j.stage || j.status} {j.progress_pct != null ? `${j.progress_pct}%` : ""}</span>
                        <div className="flex items-center gap-2">
                          <StatusBadge status={j.status} />
                          {(j.status === "QUEUED" || j.status === "RUNNING" || j.status === "CLAIMED") && (
                            <button
                              onClick={async () => {
                                await apiPost(`/api/research/jobs/${j.job_id}/cancel`);
                                setResearchJobs(await apiGet("/api/research/jobs?limit=15"));
                              }}
                              className="px-2 py-0.5 rounded border"
                              style={{ borderColor: "var(--border)" }}
                            >
                              Cancel
                            </button>
                          )}
                          {j.status === "SUCCEEDED" && (
                            <button
                              onClick={async () => {
                                const res: any = await apiGet(`/api/research/jobs/${j.job_id}/result`);
                                if (j.job_type === "strategy_compare") setStratCmp(res.result);
                                if (j.job_type === "ml_evaluate") setMlEval(res.result);
                                if (j.job_type === "agent_attribution") setAttrOut(res.result);
                              }}
                              className="px-2 py-0.5 rounded border"
                              style={{ borderColor: "var(--border)" }}
                            >
                              Open Result
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {sysOps?.control_plane?.services && (
                  <div className="pt-3 mt-2 border-t space-y-2" style={{ borderColor: "var(--border)" }}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-bold">AUTONOMOUS OPERATIONS CONTROL PLANE</span>
                      <span style={{ color: "var(--text-secondary)" }}>
                        Running: {sysOps.control_plane.summary?.running ?? 0} · Degraded: {sysOps.control_plane.summary?.degraded ?? 0} · Stopped: {sysOps.control_plane.summary?.stopped ?? 0} · Blocked: {sysOps.control_plane.summary?.blocked ?? 0} · Failed: {sysOps.control_plane.summary?.failed ?? 0}
                        {sysOps.control_plane.news_sources ? ` · News Sources: ${sysOps.control_plane.news_sources.healthy}/${sysOps.control_plane.news_sources.total} healthy (${sysOps.control_plane.news_sources.disabled} disabled)` : ""}
                      </span>
                    </div>
                    {(sysOps.control_plane.alerts || []).length > 0 && (
                      <div className="space-y-1">
                        {sysOps.control_plane.alerts.map((al: any, idx: number) => (
                          <div key={idx} className="px-2 py-1 rounded border" style={{ borderColor: "#f59e0b", color: "#f59e0b" }}>
                            [{al.severity}] {al.code}: {al.message}
                          </div>
                        ))}
                      </div>
                    )}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      {sysOps.control_plane.services.map((svc: any) => (
                        <div key={svc.service_id} className="rounded border p-2 flex items-center justify-between gap-2" style={{ borderColor: "var(--border)" }}>
                          <div className="min-w-0">
                            <div className="font-semibold truncate">{svc.name}</div>
                            <div className="truncate" style={{ color: "var(--text-secondary)" }}>
                              {svc.category} · act={svc.activity_state || "UNKNOWN"} · fresh={svc.data_freshness || "UNKNOWN"} {svc.expected_interval_seconds ? `· every ${svc.expected_interval_seconds}s` : ""} {svc.lag_seconds != null ? `· lag=${svc.lag_seconds}s` : ""} {svc.last_error ? `· err=${svc.last_error}` : ""}
                            </div>
                          </div>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <StatusBadge status={svc.status} />
                            {svc.controllable && (
                              <button
                                onClick={async () => {
                                  const act = svc.enabled ? "stop" : "start";
                                  await apiPost(`/api/system/services/${svc.service_id}/${act}`);
                                  setSysOps(await apiGet("/api/system/operations"));
                                }}
                                className="px-2 py-0.5 rounded border"
                                style={{ borderColor: "var(--border)" }}
                              >
                                {svc.enabled ? "Stop" : "Start"}
                              </button>
                            )}
                            {svc.restartable && (
                              <button
                                onClick={async () => {
                                  await apiPost(`/api/system/services/${svc.service_id}/restart`);
                                  setSysOps(await apiGet("/api/system/operations"));
                                }}
                                className="px-2 py-0.5 rounded border"
                                style={{ borderColor: "var(--border)" }}
                              >
                                Restart
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs mono">
              <div className="rounded-lg border p-4 space-y-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="font-bold">PAGE A: HISTORICAL DATA COVERAGE (IST / Asia/Kolkata)</div>
                {(histCoverage?.coverage || []).length === 0 ? (
                  <div style={{ color: "var(--text-secondary)" }}>Click "Refresh Coverage" or "Backfill 90d (15m)" to inspect stored candles.</div>
                ) : (
                  <div className="space-y-1">
                    {histCoverage.coverage.map((c: any, idx: number) => (
                      <div key={idx} className="border-b py-1 space-y-0.5" style={{ borderColor: "var(--border)" }}>
                        <div className="flex justify-between">
                          <span>{c.instrument} {c.timeframe} ({c.candle_count} bars · {c.calendar_span_days ?? 0}d)</span>
                          <StatusBadge status={c.readiness_tier || (c.target_2000_met ? "PASS" : "INSUFFICIENT")} />
                        </div>
                        <div style={{ color: "var(--text-secondary)" }}>
                          {c.actual_start ? new Date(c.actual_start).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) : "--"} → {c.actual_end ? new Date(c.actual_end).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) : "--"}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <div className="rounded-lg border p-4 space-y-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="flex items-center justify-between">
                  <span className="font-bold">PAGE B: LIVE TICK &amp; OPTIONS COLLECTORS</span>
                  <div className="flex gap-1">
                    <button
                      onClick={async () => {
                        const rc = await apiPost(recStatus?.enabled ? "/api/recorder/stop" : "/api/recorder/start");
                        setRecStatus(rc);
                      }}
                      className="px-2 py-0.5 rounded border"
                      style={{ borderColor: "var(--border)" }}
                    >
                      {recStatus?.enabled ? "Stop Ticks" : "Start Ticks"}
                    </button>
                    <button
                      onClick={async () => {
                        const oc = await apiPost(optColStatus?.enabled ? "/api/options/collector/stop" : "/api/options/collector/start");
                        setOptColStatus(oc);
                      }}
                      className="px-2 py-0.5 rounded border"
                      style={{ borderColor: "var(--border)" }}
                    >
                      {optColStatus?.enabled ? "Stop Opts" : "Start Opts"}
                    </button>
                  </div>
                </div>
                {recStatus ? (
                  <div className="space-y-1">
                    <div>Ticks: {String(recStatus.enabled)} · Recorded: {recStatus.recorded_count} · Dropped: {recStatus.dropped_count ?? 0} · Files: {recStatus.files_count}</div>
                    <div style={{ color: "var(--text-secondary)" }}>Disk: {recStatus.disk_bytes}B / {recStatus.max_disk_mb ?? 512}MB · Free Disk: {recStatus.available_disk_mb ?? "--"}MB {recStatus.paused_reason ? `(${recStatus.paused_reason})` : ""}</div>
                    {optColStatus && (
                      <div style={{ color: "var(--text-secondary)" }}>Options Snapshots: {String(optColStatus.enabled)} · Captured: {optColStatus.captured_count ?? 0} · Interval: {optColStatus.interval_seconds}s</div>
                    )}
                  </div>
                ) : (
                  <div style={{ color: "var(--text-secondary)" }}>Click "Refresh Coverage" to view recorder &amp; options collector status.</div>
                )}
                {dailyReport && (
                  <div className="pt-2 border-t" style={{ borderColor: "var(--border)" }}>
                    <div className="flex justify-between">
                      <span>Daily Data Quality Grade</span>
                      <StatusBadge status={dailyReport.quality_grade || "UNAVAILABLE"} />
                    </div>
                    {(dailyReport.warnings || []).length > 0 && (
                      <div style={{ color: "var(--warn)" }}>{dailyReport.warnings.join(" | ")}</div>
                    )}
                  </div>
                )}
              </div>
            </div>

            {stratCmp?.strategies && (
              <div className="rounded-lg border p-4 space-y-2 text-xs mono overflow-x-auto" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="font-bold">PAGE E: STRATEGY COMPARISON ({stratCmp.bars_evaluated} bars · Cost Schedule: {stratCmp.cost_schedule_version})</div>
                <table className="w-full">
                  <thead className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                    <tr>
                      <th className="py-1.5 text-left">Strategy</th>
                      <th className="py-1.5 text-right">Trades</th>
                      <th className="py-1.5 text-right">Gross PnL</th>
                      <th className="py-1.5 text-right">Costs</th>
                      <th className="py-1.5 text-right">Net PnL</th>
                      <th className="py-1.5 text-right">Win Rate</th>
                      <th className="py-1.5 text-right">PF</th>
                      <th className="py-1.5 text-right">Max DD</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stratCmp.strategies.map((st: any) => (
                      <tr key={st.strategy_id} className="border-b" style={{ borderColor: "var(--border)" }}>
                        <td className="py-1.5 font-semibold">{st.strategy_id}</td>
                        <td className="py-1.5 text-right">{st.trade_count}</td>
                        <td className="py-1.5 text-right">₹{st.gross_pnl_inr}</td>
                        <td className="py-1.5 text-right">₹{st.total_costs_inr}</td>
                        <td className="py-1.5 text-right font-bold" style={{ color: (st.net_pnl_inr ?? 0) >= 0 ? "var(--up)" : "var(--down)" }}>₹{st.net_pnl_inr ?? "--"}</td>
                        <td className="py-1.5 text-right">{st.win_rate != null ? `${(st.win_rate * 100).toFixed(1)}%` : "--"}</td>
                        <td className="py-1.5 text-right">{st.profit_factor ?? "--"}</td>
                        <td className="py-1.5 text-right">₹{st.max_drawdown_inr}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {attrOut?.leave_one_out && (
              <div className="rounded-lg border p-4 space-y-2 text-xs mono overflow-x-auto" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="font-bold">PAGE D: 20-AGENT ATTRIBUTION ({attrOut.sample_size} bars · Baseline PnL: ₹{attrOut.baseline_ensemble_pnl_inr})</div>
                <table className="w-full">
                  <thead className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                    <tr>
                      <th className="py-1.5 text-left">Agent</th>
                      <th className="py-1.5 text-right">Inc. PnL</th>
                      <th className="py-1.5 text-right">Changed Decisions</th>
                      <th className="py-1.5 text-right">Classification</th>
                    </tr>
                  </thead>
                  <tbody>
                    {attrOut.leave_one_out.map((l: any) => (
                      <tr key={l.agent_id} className="border-b" style={{ borderColor: "var(--border)" }}>
                        <td className="py-1.5">{l.agent_id} ({l.slug})</td>
                        <td className="py-1.5 text-right">₹{l.incremental_pnl_inr}</td>
                        <td className="py-1.5 text-right">{l.changed_decisions}</td>
                        <td className="py-1.5 text-right"><StatusBadge status={l.classification} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {mlEval && (
              <div className="rounded-lg border p-4 text-xs mono flex flex-wrap gap-6" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div>
                  <div style={{ color: "var(--text-secondary)" }}>PAGE F: ML MODEL LAB ({mlEval.total_bars ?? 0} bars)</div>
                  <div className="mt-1"><StatusBadge status={mlEval.model_status || "NO_DEMONSTRATED_EDGE"} /></div>
                </div>
                <div>
                  <div style={{ color: "var(--text-secondary)" }}>ACC / BALANCED / AUC</div>
                  <div className="font-bold">{mlEval.accuracy != null ? `${(mlEval.accuracy * 100).toFixed(1)}%` : "--"} / {mlEval.balanced_accuracy != null ? `${(mlEval.balanced_accuracy * 100).toFixed(1)}%` : "--"} / {mlEval.roc_auc ?? "--"}</div>
                </div>
                <div>
                  <div style={{ color: "var(--text-secondary)" }}>BRIER / LOG LOSS / OOS</div>
                  <div className="font-bold">{mlEval.brier_score ?? "--"} / {mlEval.log_loss ?? "--"} / {mlEval.samples ?? 0}</div>
                </div>
              </div>
            )}
          </div>
          );
        })()}

        {/* PHASE 10: ADMIN ORDERS & IST CALENDAR */}
        {view === "orders" && (
          <div className="space-y-4">
            <div className="rounded-lg border p-4 flex flex-wrap items-center justify-between gap-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div>
                <h2 className="text-sm font-bold">Admin Orders &amp; Trade History (Asia/Kolkata)</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>Server-paginated ledger with explicit Option Type, Side, Position Effect, Security ID, and audit trail.</p>
              </div>
              <div className="flex gap-2">
                <input
                  value={ordersSearch}
                  onChange={(e) => setOrdersSearch(e.target.value)}
                  placeholder="Search order ID / symbol / securityId"
                  className="px-2.5 py-1.5 rounded text-xs mono border"
                  style={{ background: "var(--bg-app)", borderColor: "var(--border)" }}
                />
                <button onClick={() => void loadAdminOrders()} className="px-3 py-1.5 rounded text-xs font-bold text-white" style={{ background: "var(--accent)" }}>
                  Refresh Orders
                </button>
              </div>
            </div>

            {calendarData?.days?.length > 0 && (
              <div className="rounded-lg border p-3 text-xs mono flex flex-wrap gap-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <span className="font-bold mr-2">IST DAILY ACTIVITY:</span>
                {calendarData.days.slice(0, 10).map((d: any) => (
                  <span key={d.date_ist} className="px-2 py-1 rounded border" style={{ borderColor: "var(--border)" }}>
                    {d.date_ist}: {d.orders} ord ({d.filled} filled · ₹{d.fees_inr} fees)
                  </span>
                ))}
              </div>
            )}

            <div className="rounded-lg border p-4 overflow-x-auto text-xs mono" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <table className="w-full">
                <thead className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                  <tr>
                    <th className="py-1.5 text-left">Placed (IST)</th>
                    <th className="py-1.5 text-left">Contract / Security ID</th>
                    <th className="py-1.5 text-left">Side · Type</th>
                    <th className="py-1.5 text-left">Effect</th>
                    <th className="py-1.5 text-right">Lots</th>
                    <th className="py-1.5 text-right">Fill Price</th>
                    <th className="py-1.5 text-right">Fees</th>
                    <th className="py-1.5 text-center">Status</th>
                    <th className="py-1.5 text-center">Origin</th>
                    <th className="py-1.5 text-right">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {(ordersData?.orders || []).map((o: any) => (
                    <tr key={o.client_order_id} className="border-b" style={{ borderColor: "var(--border)" }}>
                      <td className="py-1.5">{o.created_at_ist ? o.created_at_ist.slice(0, 19).replace("T", " ") : "--"}</td>
                      <td className="py-1.5">{o.trading_symbol || o.canonical_symbol} ({o.security_id})</td>
                      <td className="py-1.5 font-bold">{o.side} · {o.option_type ? (o.option_type === "CE" ? "CALL (CE)" : "PUT (PE)") : "LEGACY"}</td>
                      <td className="py-1.5">{o.position_effect || "--"}</td>
                      <td className="py-1.5 text-right">{o.filled_lots}/{o.lots}</td>
                      <td className="py-1.5 text-right">{o.average_fill_price != null ? `₹${o.average_fill_price}` : "--"}</td>
                      <td className="py-1.5 text-right">₹{o.fees_inr ?? 0}</td>
                      <td className="py-1.5 text-center"><StatusBadge status={o.status} /></td>
                      <td className="py-1.5 text-center"><StatusBadge status={o.origin} /></td>
                      <td className="py-1.5 text-right">
                        <button
                          onClick={async () => {
                            try {
                              setOrderDetail(await apiGet(`/api/orders/${o.client_order_id}`));
                            } catch (e: any) {
                              setError(e?.message || "Failed to load order detail");
                            }
                          }}
                          className="px-2 py-0.5 rounded border"
                          style={{ borderColor: "var(--border)" }}
                        >
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                  {(!ordersData?.orders || ordersData.orders.length === 0) && (
                    <tr><td colSpan={10} className="py-4 text-center" style={{ color: "var(--text-secondary)" }}>Click "Refresh Orders" to load persisted orders.</td></tr>
                  )}
                </tbody>
              </table>
            </div>

            {orderDetail && (
              <div className="rounded-lg border p-4 space-y-2 text-xs mono" style={{ background: "var(--bg-panel)", borderColor: "var(--accent)" }}>
                <div className="flex justify-between items-center">
                  <span className="font-bold">ORDER DETAIL: {orderDetail.order.client_order_id}</span>
                  <button onClick={() => setOrderDetail(null)} className="px-2 py-0.5 rounded border" style={{ borderColor: "var(--border)" }}>Close</button>
                </div>
                <div>Contract: {orderDetail.order.trading_symbol || orderDetail.order.canonical_symbol} · Security ID: {orderDetail.order.security_id} · Asset: {orderDetail.order.asset_class}</div>
                <div>Side: {orderDetail.order.side} · Option Type: {orderDetail.order.option_type || "LEGACY"} · Strike: {orderDetail.order.strike_inr ?? "--"} · Effect: {orderDetail.order.position_effect || "--"}</div>
                <div>Risk Verdict: {orderDetail.risk_decision?.verdict || "NONE"} · Reason: {orderDetail.risk_decision?.reason || "--"}</div>
                <div>Fills: {orderDetail.fills?.length || 0} · Events: {orderDetail.events?.length || 0}</div>
              </div>
            )}
          </div>
        )}

        {/* PHASE 10: PORTFOLIO, P&L & WALLET SEPARATION */}
        {view === "portfolio" && (
          <div className="space-y-4">
            <div className="rounded-lg border p-4 flex flex-wrap items-center justify-between gap-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div>
                <h2 className="text-sm font-bold">Portfolio, Live P&amp;L &amp; Wallet Separation</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>Paper Wallet and Live Broker Funds are strictly separated. Zero fabricated balances.</p>
              </div>
              <button onClick={() => void loadPortfolio()} className="px-3 py-1.5 rounded text-xs font-bold text-white" style={{ background: "var(--accent)" }}>
                Refresh Portfolio
              </button>
            </div>

            {autoStatus && (
              <div className="rounded-lg border p-3 text-xs mono flex flex-wrap justify-between gap-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <span className="font-bold">{autoStatus.status_banner}</span>
                <div className="flex flex-wrap gap-2">
                  <StatusBadge status={autoStatus.auto_analysis_enabled ? "AUTO_ANALYSIS_ON" : "AUTO_ANALYSIS_OFF"} />
                  <StatusBadge status={autoStatus.paper_auto_execute_enabled ? "PAPER_AUTO_ON" : "PAPER_AUTO_OFF"} />
                  <StatusBadge status={autoStatus.live_execution_enabled ? "LIVE_ON" : "LIVE_NOT_ENABLED"} />
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs mono">
              <div className="rounded-lg border p-4 space-y-1.5" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="font-bold">PAPER WALLET (SIMULATED — INR)</div>
                <div>Starting Balance: ₹{walletData?.paper_wallet?.starting_balance_inr?.toLocaleString("en-IN") ?? "--"}</div>
                <div>Available Paper Cash: ₹{walletData?.paper_wallet?.available_cash_inr?.toLocaleString("en-IN") ?? "--"}</div>
                <div>Simulated Margin Used: ₹{walletData?.paper_wallet?.margin_used_inr?.toLocaleString("en-IN") ?? "--"}</div>
                <div style={{ color: "var(--text-secondary)" }}>Source: {walletData?.paper_wallet?.source || "paper_ledger"} · As of: {walletData?.paper_wallet?.as_of || "--"}</div>
              </div>
              <div className="rounded-lg border p-4 space-y-1.5" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="font-bold">LIVE BROKER FUNDS</div>
                <div style={{ color: "#f59e0b" }}>{walletData?.live_broker_funds?.message || "Unavailable — broker funds API not connected"}</div>
                <div>Status: <StatusBadge status="UNAVAILABLE" /></div>
              </div>
            </div>

            {portfolioData && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs mono">
                <div className="rounded-lg border p-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                  <div style={{ color: "var(--text-secondary)" }}>NET P&amp;L (PAPER · INR)</div>
                  <div className="text-lg font-bold">₹{portfolioData.net_pnl_inr}</div>
                </div>
                <div className="rounded-lg border p-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                  <div style={{ color: "var(--text-secondary)" }}>REALIZED / FEES</div>
                  <div className="text-lg font-bold">₹{portfolioData.realized_pnl_inr} / ₹{portfolioData.fees_inr}</div>
                </div>
                <div className="rounded-lg border p-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                  <div style={{ color: "var(--text-secondary)" }}>ORDERS / FILLED</div>
                  <div className="text-lg font-bold">{portfolioData.total_orders} / {portfolioData.filled_orders}</div>
                </div>
                <div className="rounded-lg border p-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                  <div style={{ color: "var(--text-secondary)" }}>OPEN / CLOSED POS</div>
                  <div className="text-lg font-bold">{portfolioData.open_positions} / {portfolioData.closed_positions}</div>
                </div>
              </div>
            )}
          </div>
        )}
        {/* WHATSAPP (BAILEYS) LOGIN, GROUP SETUP & BRANDED PDF REPORTS */}
        {view === "whatsapp" && (
          <div className="space-y-4">
            <div className="rounded-lg border p-4 flex flex-wrap items-center justify-between gap-2" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div>
                <h2 className="text-sm font-bold">WhatsApp Group Notifications &amp; Daily EOD PDF (Baileys)</h2>
                <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                  Scan the QR code with WhatsApp → Linked Devices, pick your trading group, and receive live order alerts, market open/close updates, custom commands, and branded StillWorks EOD PDF reports.
                </p>
              </div>
              <div className="flex flex-wrap gap-2 items-center">
                <StatusBadge status={waStatus?.status || "DISCONNECTED"} />
                <button onClick={() => void loadWhatsApp()} className="px-3 py-1.5 rounded text-xs font-bold border" style={{ borderColor: "var(--border)" }}>
                  Refresh Status
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs mono">
              {/* Login / QR Card */}
              <div className="rounded-lg border p-4 space-y-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="font-bold">1. WHATSAPP LINKED DEVICE LOGIN</div>
                {waStatus?.connected ? (
                  <div className="space-y-1.5">
                    <div className="text-emerald-400 font-bold">Connected to WhatsApp</div>
                    <div>Account: {waStatus.me_name || waStatus.me_jid || "--"}</div>
                    <div style={{ color: "var(--text-secondary)" }}>Last sent: {waStatus.last_sent_at || "never"}</div>
                    <button
                      disabled={waBusy}
                      onClick={async () => {
                        setWaBusy(true);
                        try {
                          await apiPost("/api/whatsapp/logout");
                          await loadWhatsApp();
                          setNotice("Logged out from WhatsApp.");
                        } catch (e: any) { setError(e?.message || "Logout failed"); }
                        finally { setWaBusy(false); }
                      }}
                      className="px-3 py-1.5 rounded text-xs font-bold border border-rose-500/50 text-rose-300"
                    >
                      Disconnect / Logout
                    </button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {waStatus?.qr_data_url ? (
                      <div className="space-y-2">
                        <div style={{ color: "var(--text-secondary)" }}>Open WhatsApp → Linked Devices → Link a Device → Scan this QR:</div>
                        <img src={waStatus.qr_data_url} alt="WhatsApp QR Login" className="w-64 h-64 bg-white p-2 rounded border" />
                        <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>QR updated: {waStatus.qr_updated_at || "--"}</div>
                      </div>
                    ) : (
                      <div style={{ color: "var(--text-secondary)" }}>
                        Status: <b>{waStatus?.status || "DISCONNECTED"}</b> {waStatus?.last_error ? `(${waStatus.last_error})` : ""}
                      </div>
                    )}
                    <div className="flex flex-wrap gap-2">
                      <button
                        disabled={waBusy}
                        onClick={async () => {
                          setWaBusy(true);
                          try {
                            await apiPost("/api/whatsapp/connect", { reset_auth: false });
                            await loadWhatsApp();
                            setTimeout(() => void loadWhatsApp(), 2500);
                          } catch (e: any) { setError(e?.message || "Connect failed"); }
                          finally { setWaBusy(false); }
                        }}
                        className="px-3 py-1.5 rounded text-xs font-bold text-white"
                        style={{ background: "var(--up)" }}
                      >
                        {waBusy ? "Connecting..." : "Generate QR / Connect"}
                      </button>
                      <button
                        disabled={waBusy}
                        onClick={async () => {
                          setWaBusy(true);
                          try {
                            await apiPost("/api/whatsapp/connect", { reset_auth: true });
                            await loadWhatsApp();
                            setTimeout(() => void loadWhatsApp(), 2500);
                          } catch (e: any) { setError(e?.message || "Reset login failed"); }
                          finally { setWaBusy(false); }
                        }}
                        className="px-3 py-1.5 rounded text-xs font-bold border"
                        style={{ borderColor: "var(--border)" }}
                      >
                        Fresh QR (Reset Session)
                      </button>
                    </div>
                  </div>
                )}
              </div>

              {/* Group Picker & Alerts Card */}
              <div className="rounded-lg border p-4 space-y-3" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
                <div className="font-bold">2. TARGET GROUP &amp; TEST ACTIONS</div>
                <div className="space-y-1">
                  <label style={{ color: "var(--text-secondary)" }}>Select WhatsApp Group</label>
                  <select
                    value={waGroupJid}
                    onChange={(e) => setWaGroupJid(e.target.value)}
                    className="w-full rounded px-2.5 py-1.5 text-xs mono border"
                    style={{ background: "var(--bg-app)", borderColor: "var(--border)" }}
                  >
                    <option value="">-- Select a group --</option>
                    {waGroups.map((g: any) => (
                      <option key={g.jid} value={g.jid}>
                        {g.name} ({g.participants_count} members)
                      </option>
                    ))}
                  </select>
                  {waStatus?.config?.target_group_jid && (
                    <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
                      Active group: {waStatus.config.target_group_name || waStatus.config.target_group_jid}
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    disabled={waBusy || !waGroupJid}
                    onClick={async () => {
                      setWaBusy(true);
                      try {
                        const grp = waGroups.find((g: any) => g.jid === waGroupJid);
                        await apiPost("/api/whatsapp/config", {
                          target_group_jid: waGroupJid,
                          target_group_name: grp?.name || "",
                        });
                        await loadWhatsApp();
                        setNotice(`Saved target WhatsApp group: ${grp?.name || waGroupJid}`);
                      } catch (e: any) { setError(e?.message || "Save failed"); }
                      finally { setWaBusy(false); }
                    }}
                    className="px-3 py-1.5 rounded text-xs font-bold text-white"
                    style={{ background: "var(--accent)" }}
                  >
                    Save Target Group
                  </button>
                  <button
                    disabled={waBusy || !waStatus?.connected}
                    onClick={async () => {
                      setWaBusy(true);
                      try {
                        const res: any = await apiPost("/api/whatsapp/test");
                        if (res?.ok) setNotice("Test WhatsApp message sent!");
                        else setError(res?.error || "Failed to send test message");
                      } catch (e: any) { setError(e?.message || "Test send failed"); }
                      finally { setWaBusy(false); }
                    }}
                    className="px-3 py-1.5 rounded text-xs font-bold border"
                    style={{ borderColor: "var(--border)" }}
                  >
                    Send Test Message
                  </button>
                </div>

                <div className="pt-2 border-t space-y-2" style={{ borderColor: "var(--border)" }}>
                  <div className="font-bold">3. MARKET ALERTS &amp; BRANDED EOD PDF</div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      disabled={waBusy || !waStatus?.connected}
                      onClick={async () => {
                        setWaBusy(true);
                        try {
                          const r: any = await apiPost("/api/whatsapp/market-alert?event=OPEN");
                          if (r?.ok) setNotice("Market OPEN alert sent to WhatsApp group!");
                          else setError(r?.error || "Failed");
                        } finally { setWaBusy(false); }
                      }}
                      className="px-2.5 py-1 rounded border text-[11px]"
                      style={{ borderColor: "var(--border)" }}
                    >
                      Send Market OPEN Alert
                    </button>
                    <button
                      disabled={waBusy || !waStatus?.connected}
                      onClick={async () => {
                        setWaBusy(true);
                        try {
                          const r: any = await apiPost("/api/whatsapp/market-alert?event=CLOSE");
                          if (r?.ok) setNotice("Market CLOSE alert sent to WhatsApp group!");
                          else setError(r?.error || "Failed");
                        } finally { setWaBusy(false); }
                      }}
                      className="px-2.5 py-1 rounded border text-[11px]"
                      style={{ borderColor: "var(--border)" }}
                    >
                      Send Market CLOSE Alert
                    </button>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="date"
                      value={waReportDate}
                      onChange={(e) => setWaReportDate(e.target.value)}
                      className="px-2 py-1 rounded border text-xs mono"
                      style={{ background: "var(--bg-app)", borderColor: "var(--border)" }}
                    />
                    <button
                      disabled={waBusy || !waStatus?.connected}
                      onClick={async () => {
                        setWaBusy(true);
                        try {
                          const r: any = await apiPost(`/api/whatsapp/send-report?report_date=${waReportDate}`);
                          if (r?.ok) setNotice(`Sent ${r.filename} (${r.orders_count} orders) to WhatsApp group!`);
                          else setError(r?.error || "Failed to send PDF report");
                        } finally { setWaBusy(false); }
                      }}
                      className="px-3 py-1 rounded text-xs font-bold text-white"
                      style={{ background: "var(--up)" }}
                    >
                      Send EOD PDF to Group
                    </button>
                    <a
                      href={`/api/whatsapp/report-preview?report_date=${waReportDate}`}
                      target="_blank"
                      rel="noreferrer"
                      className="px-2.5 py-1 rounded border text-[11px]"
                      style={{ borderColor: "var(--border)" }}
                    >
                      Preview PDF
                    </a>
                  </div>
                </div>
              </div>
            </div>

            <div className="rounded-lg border p-4 text-xs mono space-y-1.5" style={{ background: "var(--bg-panel)", borderColor: "var(--border)" }}>
              <div className="font-bold">GROUP COMMANDS (TYPE IN YOUR WHATSAPP GROUP)</div>
              <div style={{ color: "var(--text-secondary)" }}>
                <code>!last</code> (last trade/order) · <code>!pnl [YYYY-MM-DD]</code> (daily P&amp;L) · <code>!positions</code> (open positions) · <code>!price</code> (live CRUDEOIL/CRUDEOILM) · <code>!status</code> (mode &amp; safety) · <code>!report [YYYY-MM-DD]</code> (branded StillWorks EOD PDF) · <code>!help</code> (menu)
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
