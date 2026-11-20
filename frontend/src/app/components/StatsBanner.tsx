import React, { useMemo } from "react";
import { CompanyMarketData } from "../hooks/useWebSocket";
import { getDaysToExpiry } from "./DashboardHeader";

interface StatsBannerProps {
  data: Record<string, CompanyMarketData>;
  historicalStats?: {
    yesterday_avg_premium: number;
    yesterday_vix: number;
  };
}

export default function StatsBanner({ data, historicalStats }: StatsBannerProps) {
  const daysToExpiry = getDaysToExpiry();

  const stats = useMemo(() => {
    const list = Object.values(data).map(item => {
      const current_percent = item.current_bid_percent;
      const next_percent = item.next_bid_percent;
      const far_percent = item.far_bid_percent;
      return {
        ...item,
        current_percent,
        next_percent,
        far_percent,
      };
    }).filter(
      item => item.cmp > 0 && item.symbol !== "INDIAVIX" && item.current_percent !== 0
    );
    const total = list.length;

    if (total === 0) {
      return {
        total: 0,
        premiumCount: 0,
        discountCount: 0,
        weightedAvgCurrent: 0,
        weightedAvgNext: 0,
        weightedAvgFar: 0,
        topPremium: [] as CompanyMarketData[],
        topDiscounted: [] as CompanyMarketData[],
      };
    }

    let premiumCount = 0;
    let discountCount = 0;
    let sumWeightedCurrent = 0;
    let sumWeightedNext = 0;
    let sumWeightedFar = 0;
    let sumWeight = 0;
    let sumWeightNext = 0;
    let sumWeightFar = 0;

    list.forEach((item) => {
      if (item.current_percent > 0) {
        premiumCount++;
      } else if (item.current_percent < 0) {
        discountCount++;
      }

      const weight = item.cmp * item.lot_size;
      sumWeightedCurrent += item.current_percent * weight;
      sumWeight += weight;

      // Only include an expiry in its average when at least one side actually
      // has a quote. Otherwise a missing contract would drag the average to 0.
      const hasNext = item.next_bid_available ?? item.next_percent !== 0;
      const hasFar = item.far_bid_available ?? item.far_percent !== 0;

      if (hasNext) {
        sumWeightedNext += item.next_percent * weight;
        sumWeightNext += weight;
      }
      if (hasFar) {
        sumWeightedFar += item.far_percent * weight;
        sumWeightFar += weight;
      }
    });

    const weightedAvgCurrent = sumWeight > 0 ? (sumWeightedCurrent / sumWeight) : 0.0;
    const weightedAvgNext = sumWeightNext > 0 ? (sumWeightedNext / sumWeightNext) : null;
    const weightedAvgFar = sumWeightFar > 0 ? (sumWeightedFar / sumWeightFar) : null;

    // Top 5 premium stocks (most positive current_percent first)
    const topPremium = [...list]
      .filter(item => item.current_percent > 0)
      .sort((a, b) => b.current_percent - a.current_percent)
      .slice(0, 5);

    // Top 5 discounted stocks (most negative current_percent first)
    const topDiscounted = [...list]
      .filter(item => item.current_percent < 0)
      .sort((a, b) => a.current_percent - b.current_percent)
      .slice(0, 5);

    return {
      total,
      premiumCount,
      discountCount,
      weightedAvgCurrent,
      weightedAvgNext,
      weightedAvgFar,
      topPremium,
      topDiscounted,
    };
  }, [data]);

  // Historical comparison — India VIX only
  const yesterdayVix = historicalStats?.yesterday_vix;
  const hasHistoricalVix = yesterdayVix != null && yesterdayVix > 0;

  // Current VIX
  const currentVix = data["INDIAVIX"]?.cmp ?? 0.0;
  const vixPercentChange = hasHistoricalVix ? ((currentVix - yesterdayVix!) / yesterdayVix!) * 100 : null;

  // Format percentage display
  const fmtPct = (val: number | null) => {
    if (val == null) {
      return { text: "—", color: 'text-slate-400' };
    }
    const prefix = val >= 0 ? "+" : "";
    const color = val >= 0 ? 'text-emerald-400' : 'text-rose-400';
    return { text: `${prefix}${val.toFixed(3)}%`, color };
  };

  const currentFmt = fmtPct(stats.weightedAvgCurrent);
  const nextFmt = fmtPct(stats.weightedAvgNext);
  const farFmt = fmtPct(stats.weightedAvgFar);

  return (
    <div className="flex flex-col gap-3 w-full mb-1">
      {/* Total Contracts Banner */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl px-4 py-2.5 backdrop-blur-sm flex items-center justify-between">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">All Contracts</span>
        <span className="text-lg font-bold text-slate-200 font-mono">{stats.total}</span>
      </div>

      {/* 5 Stat Cards Row */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 w-full">
        {/* Market Sentiment */}
        <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-3.5 backdrop-blur-sm flex flex-col justify-between">
          <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Sentiment</span>
          <div className="flex items-baseline gap-1.5 mt-1.5">
            <span className="text-xl font-bold text-emerald-400">{stats.premiumCount}</span>
            <span className="text-[10px] text-slate-400">P</span>
            <span className="text-slate-600 text-[10px]">/</span>
            <span className="text-xl font-bold text-rose-400">{stats.discountCount}</span>
            <span className="text-[10px] text-slate-400">D</span>
          </div>
          <div className="w-full bg-slate-900 rounded-full h-1.5 mt-2 overflow-hidden flex">
            <div
              className="bg-emerald-500 h-full transition-all duration-500"
              style={{ width: `${stats.total > 0 ? (stats.premiumCount / stats.total) * 100 : 50}%` }}
            />
            <div
              className="bg-rose-500 h-full transition-all duration-500"
              style={{ width: `${stats.total > 0 ? (stats.discountCount / stats.total) * 100 : 50}%` }}
            />
          </div>
        </div>

        {/* Current Month Avg % */}
        <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-3.5 backdrop-blur-sm flex flex-col justify-between">
          <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Current Month</span>
          <div className="mt-1.5 flex items-baseline gap-1.5">
            <span className={`text-xl font-bold font-mono ${currentFmt.color}`}>
              {currentFmt.text}
            </span>
          </div>
          <span className="text-[10px] text-slate-500 mt-1.5">{daysToExpiry}d to expiry</span>
        </div>

        {/* Next Month Avg % */}
        <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-3.5 backdrop-blur-sm flex flex-col justify-between">
          <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Next Month</span>
          <div className="mt-1.5 flex items-baseline gap-1.5">
            <span className={`text-xl font-bold font-mono ${nextFmt.color}`}>
              {nextFmt.text}
            </span>
          </div>
          <span className="text-[10px] text-slate-500 mt-1.5">Weighted avg premium</span>
        </div>

        {/* Far Month Avg % */}
        <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-3.5 backdrop-blur-sm flex flex-col justify-between">
          <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Far Month</span>
          <div className="mt-1.5 flex items-baseline gap-1.5">
            <span className={`text-xl font-bold font-mono ${farFmt.color}`}>
              {farFmt.text}
            </span>
          </div>
          <span className="text-[10px] text-slate-500 mt-1.5">Weighted avg premium</span>
        </div>

        {/* India VIX */}
        <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-3.5 backdrop-blur-sm flex flex-col justify-between">
          <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">India VIX</span>
          <div className="mt-1.5 flex items-baseline gap-1.5">
            <span className="text-xl font-bold font-mono text-slate-200">
              {currentVix > 0 ? currentVix.toFixed(2) : "—"}
            </span>
            {currentVix > 0 && vixPercentChange != null && (
              <span className={`text-xs font-semibold font-mono ${vixPercentChange >= 0 ? 'text-emerald-500' : 'text-rose-500'}`}>
                {vixPercentChange >= 0 ? "+" : ""}{vixPercentChange.toFixed(2)}%
              </span>
            )}
          </div>
          <span className="text-[10px] text-slate-500 mt-1.5">
            {hasHistoricalVix ? `Yesterday: ${yesterdayVix!.toFixed(2)}` : "No historical data"}
          </span>
        </div>
      </div>

      {/* Top 5 Premium + Top 5 Discounted Side by Side */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 w-full">
        {/* Top 5 Premium */}
        <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col">
          <span className="text-[10px] uppercase font-bold tracking-wider text-emerald-500 mb-2">Top 5 Premium</span>
          {stats.topPremium.length === 0 ? (
            <div className="text-xs text-slate-500 italic py-2 text-center">No premium stocks currently</div>
          ) : (
            <div className="grid grid-cols-[24px_1fr_1fr_1fr] gap-y-1.5 gap-x-2 text-xs items-center">
              <span></span>
              <span className="text-[10px] uppercase font-bold text-slate-500">Symbol</span>
              <span className="text-[10px] uppercase font-bold text-slate-500 text-right">current future bid price</span>
              <span></span>
              
              {stats.topPremium.map((item, idx) => (
                <React.Fragment key={item.symbol}>
                  <span className="text-slate-500 font-mono text-left">{idx + 1}.</span>
                  <span className="font-bold text-slate-300 font-mono truncate">{item.symbol}</span>
                  <span className="text-slate-400 font-mono text-right">{(item.current_future_bid ?? 0).toFixed(2)}</span>
                  <span className="text-emerald-400 font-bold font-mono text-right">+{(item.current_percent ?? 0).toFixed(2)}%</span>
                </React.Fragment>
              ))}
            </div>
          )}
        </div>

        {/* Top 5 Discounted */}
        <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col">
          <span className="text-[10px] uppercase font-bold tracking-wider text-rose-500 mb-2">Top 5 Discounted</span>
          {stats.topDiscounted.length === 0 ? (
            <div className="text-xs text-slate-500 italic py-2 text-center">No discounted stocks currently</div>
          ) : (
            <div className="grid grid-cols-[24px_1fr_1fr_1fr] gap-y-1.5 gap-x-2 text-xs items-center">
              <span></span>
              <span className="text-[10px] uppercase font-bold text-slate-500">Symbol</span>
              <span className="text-[10px] uppercase font-bold text-slate-500 text-right">current future bid price</span>
              <span></span>

              {stats.topDiscounted.map((item, idx) => (
                <React.Fragment key={item.symbol}>
                  <span className="text-slate-500 font-mono text-left">{idx + 1}.</span>
                  <span className="font-bold text-slate-300 font-mono truncate">{item.symbol}</span>
                  <span className="text-slate-400 font-mono text-right">{(item.current_future_bid ?? 0).toFixed(2)}</span>
                  <span className="text-rose-400 font-bold font-mono text-right">{(item.current_percent ?? 0).toFixed(2)}%</span>
                </React.Fragment>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
