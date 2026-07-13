import React, { useMemo } from "react";
import { CompanyMarketData } from "../hooks/useWebSocket";

interface StatsBannerProps {
  data: Record<string, CompanyMarketData>;
}

export default function StatsBanner({ data }: StatsBannerProps) {
  const stats = useMemo(() => {
    const list = Object.values(data).filter(item => item.cmp > 0);
    const total = list.length;
    
    if (total === 0) {
      return {
        total: 0,
        premiumCount: 0,
        discountCount: 0,
        avgPremium: 0,
        topPremiumSymbol: "—",
        topPremiumVal: 0,
        topDiscountSymbol: "—",
        topDiscountVal: 0,
      };
    }

    let premiumCount = 0;
    let discountCount = 0;
    let sumPremium = 0;
    
    let topPremiumSymbol = "—";
    let topPremiumVal = -Infinity;
    
    let topDiscountSymbol = "—";
    let topDiscountVal = Infinity;

    list.forEach((item) => {
      const cur = item.current_percent;
      sumPremium += cur;
      
      if (cur > 0) {
        premiumCount++;
      } else if (cur < 0) {
        discountCount++;
      }

      if (cur > topPremiumVal) {
        topPremiumVal = cur;
        topPremiumSymbol = item.symbol;
      }
      if (cur < topDiscountVal) {
        topDiscountVal = cur;
        topDiscountSymbol = item.symbol;
      }
    });

    return {
      total,
      premiumCount,
      discountCount,
      avgPremium: sumPremium / total,
      topPremiumSymbol,
      topPremiumVal: topPremiumVal === -Infinity ? 0 : topPremiumVal,
      topDiscountSymbol,
      topDiscountVal: topDiscountVal === Infinity ? 0 : topDiscountVal,
    };
  }, [data]);

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 w-full mb-2">
      {/* Sentiment Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between">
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

      {/* Average Premium Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Avg Month Premium</span>
        <div className="mt-2 flex items-baseline gap-1">
          <span className={`text-2xl font-bold font-mono ${stats.avgPremium >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {stats.avgPremium >= 0 ? "+" : ""}{stats.avgPremium.toFixed(3)}%
          </span>
        </div>
        <span className="text-[10px] text-slate-500 mt-2">Across {stats.total} tracked underlyings</span>
      </div>

      {/* Top Premium Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Top Premium Stock</span>
        <div className="flex justify-between items-baseline mt-2">
          <span className="text-lg font-bold text-slate-200 font-mono truncate max-w-[120px]">{stats.topPremiumSymbol}</span>
          <span className="text-xl font-bold text-emerald-400 font-mono">+{stats.topPremiumVal.toFixed(2)}%</span>
        </div>
        <span className="text-[10px] text-slate-500 mt-2">Highest basis spread of current month</span>
      </div>

      {/* Top Discount Card */}
      <div className="bg-slate-950/40 border border-slate-800/80 rounded-xl p-4 backdrop-blur-sm flex flex-col justify-between">
        <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">Top Discount Stock</span>
        <div className="flex justify-between items-baseline mt-2">
          <span className="text-lg font-bold text-slate-200 font-mono truncate max-w-[120px]">{stats.topDiscountSymbol}</span>
          <span className="text-xl font-bold text-rose-400 font-mono">{stats.topDiscountVal.toFixed(2)}%</span>
        </div>
        <span className="text-[10px] text-slate-500 mt-2">Lowest basis spread of current month</span>
      </div>
    </div>
  );
}
