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
    // Filter out INDIAVIX, symbols with no price, and non-traded futures
    const list = Object.values(data).filter(
      item => item.cmp > 0 && item.symbol !== "INDIAVIX" && item.current_percent !== 0
    );
    const total = list.length;

    if (total === 0) {
      return {
        total: 0,
        premiumCount: 0,
        discountCount: 0,
        weightedAvgPremium: 0,
        topDiscounted: [],
      };
    }

    let premiumCount = 0;
    let discountCount = 0;
    let sumWeightedPercent = 0;
    let sumWeight = 0;

    list.forEach((item) => {
      const cur = item.current_percent;
      if (cur > 0) {
        premiumCount++;
      } else if (cur < 0) {
        discountCount++;
      }

      const weight = item.cmp * item.lot_size;
      sumWeightedPercent += cur * weight;
      sumWeight += weight;
    });

    const weightedAvgPremium = sumWeight > 0 ? (sumWeightedPercent / sumWeight) : 0.0;

    // Get top 5 discounted stocks (most negative current_percent first)
    const topDiscounted = [...list]
      .filter(item => item.current_percent < 0)
      .sort((a, b) => a.current_percent - b.current_percent)
      .slice(0, 5);

    return {
      total,
      premiumCount,
      discountCount,
      weightedAvgPremium,
      topDiscounted,
    };
  }, [data]);

  // Adjusted monthly premium: scale to 30 days
  const adjustedMonthlyPremium = daysToExpiry > 0
    ? (stats.weightedAvgPremium / daysToExpiry) * 30
    : stats.weightedAvgPremium;

  // Historical comparisons (only when real data exists)
  const yesterdayPremium = historicalStats?.yesterday_avg_premium;
  const yesterdayVix = historicalStats?.yesterday_vix;
  const hasHistorical = yesterdayPremium != null;
  const hasHistoricalVix = yesterdayVix != null && yesterdayVix > 0;

  // Day-over-day change in percentage points
  const premiumChange = hasHistorical ? stats.weightedAvgPremium - yesterdayPremium! : null;
  // For 30d adj: yesterday's premium scaled by yesterday's approximate days
  const yesterdayAdjPremium = hasHistorical
    ? (yesterdayPremium! / Math.max(daysToExpiry + 1, 1)) * 30
    : null;
  const adjPremiumChange = yesterdayAdjPremium != null
    ? adjustedMonthlyPremium - yesterdayAdjPremium
    : null;

  // Current VIX
  const currentVix = data["INDIAVIX"]?.cmp ?? 0.0;

  // VIX: relative % change
  const vixPercentChange = hasHistoricalVix ? ((currentVix - yesterdayVix!) / yesterdayVix!) * 100 : null;

  // Shared change badge
  const ChangeBadge = ({ value, type }: { value: number | null; type: "pct" | "pts" }) => {
    if (value == null) return null;
    const isUp = value >= 0;
    const prefix = isUp ? "+" : "";
    const suffix = type === "pct" ? "%" : "pp";
    const color = type === "pct"
      ? (isUp ? 'text-rose-500' : 'text-emerald-500')
      : (isUp ? 'text-emerald-500' : 'text-rose-500');
    return (
      <span className={`text-[10px] font-semibold font-mono ${color}`}>
        {prefix}{value.toFixed(type === "pct" ? 2 : 3)}{suffix}
      </span>
    );
  };

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4 w-full mb-2">
      {/* Sentiment Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between lg:col-span-1">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Market Sentiment</span>
        <div className="flex items-baseline gap-2 mt-2">
          <span className="text-2xl font-bold text-emerald-400">{stats.premiumCount}</span>
          <span className="text-xs text-slate-400">Premium</span>
          <span className="text-slate-600 text-xs">/</span>
          <span className="text-2xl font-bold text-rose-400">{stats.discountCount}</span>
          <span className="text-xs text-slate-400">Discount</span>
        </div>
        <div className="w-full bg-slate-900 rounded-full h-1.5 mt-3 overflow-hidden flex">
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

      {/* {N}d Premium Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between lg:col-span-1">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">{daysToExpiry}d Premium</span>
        <div className="mt-2 flex items-baseline gap-2 flex-wrap">
          <span className={`text-2xl font-bold font-mono ${stats.weightedAvgPremium >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {stats.weightedAvgPremium >= 0 ? "+" : ""}{stats.weightedAvgPremium.toFixed(3)}%
          </span>
          <ChangeBadge value={premiumChange} type="pts" />
        </div>
        <span className="text-[10px] text-slate-500 mt-2">
          {stats.total} underlyings ·
          {hasHistorical ? ` prev ${yesterdayPremium!.toFixed(3)}%` : " no prior data"}
        </span>
      </div>

      {/* 30d Adj Premium Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between lg:col-span-1">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">30d Adj Premium</span>
        <div className="mt-2 flex items-baseline gap-2 flex-wrap">
          <span className={`text-2xl font-bold font-mono ${adjustedMonthlyPremium >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {adjustedMonthlyPremium >= 0 ? "+" : ""}{adjustedMonthlyPremium.toFixed(3)}%
          </span>
          <ChangeBadge value={adjPremiumChange} type="pts" />
        </div>
        <span className="text-[10px] text-slate-500 mt-2">Scaled × 30/{daysToExpiry} days</span>
      </div>

      {/* India VIX Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between lg:col-span-1">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">India VIX</span>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold font-mono text-slate-200">
            {currentVix > 0 ? currentVix.toFixed(2) : "—"}
          </span>
          {currentVix > 0 && vixPercentChange != null && (
            <span className={`text-xs font-semibold font-mono ${vixPercentChange >= 0 ? 'text-rose-500' : 'text-emerald-500'}`}>
              {vixPercentChange >= 0 ? "+" : ""}{vixPercentChange.toFixed(2)}%
            </span>
          )}
        </div>
        <span className="text-[10px] text-slate-500 mt-2">
          {hasHistoricalVix ? `Yesterday: ${yesterdayVix!.toFixed(2)}` : "No historical data yet"}
        </span>
      </div>

      {/* Top 5 Discounted Stocks Card (Double Width) */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between lg:col-span-2 sm:col-span-2">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500 mb-2">Top 5 Discounted Stocks</span>
        <div className="flex-1 flex flex-col justify-center">
          {stats.topDiscounted.length === 0 ? (
            <div className="text-xs text-slate-500 italic py-2 text-center">No discounted stocks currently</div>
          ) : (
            <div className="grid grid-cols-5 gap-y-1.5 gap-x-2 text-xs">
              {stats.topDiscounted.map((item, idx) => (
                <React.Fragment key={item.symbol}>
                  <span className="text-slate-500 font-mono">{idx + 1}.</span>
                  <span className="font-bold text-slate-300 font-mono col-span-2 truncate">{item.symbol}</span>
                  <span className="text-slate-400 font-mono text-right">{item.cmp.toFixed(2)}</span>
                  <span className="text-rose-400 font-bold font-mono text-right">{item.current_percent.toFixed(2)}%</span>
                </React.Fragment>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
