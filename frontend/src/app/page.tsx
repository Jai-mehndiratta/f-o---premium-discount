"use client";

import React, { useEffect, useState, useMemo } from "react";
import { useWebSocket } from "./hooks/useWebSocket";
import DashboardHeader from "./components/DashboardHeader";
import StatsBanner from "./components/StatsBanner";
import FilterGroup, { FilterType } from "./components/FilterGroup";
import FoTable from "./components/FoTable";
import { CompanyMarketData } from "./hooks/useWebSocket";

export default function DashboardPage() {
  const [searchQuery, setSearchQuery] = useState("");
  const [activeFilter, setActiveFilter] = useState<FilterType>("all");
  const [bootstrapData, setBootstrapData] = useState<Record<string, CompanyMarketData>>({});
  const [isBootstrapLoading, setIsBootstrapLoading] = useState(true);
  const [historicalStats, setHistoricalStats] = useState<{
    yesterday_avg_premium: number;
    yesterday_vix: number;
  } | null>(null);
  
  const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws";
  const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

  // Connect to live WebSocket stream
  const { data: wsData, status, lastUpdated } = useWebSocket(WS_URL);

  // Fetch initial static bootstrap metadata from REST API
  useEffect(() => {
    async function fetchBootstrap() {
      try {
        const res = await fetch(`${API_URL}/api/bootstrap`);
        if (res.ok) {
          const list = await res.json();
          const mapped: Record<string, CompanyMarketData> = {};
          list.forEach((item: any) => {
            mapped[item.symbol] = {
              symbol: item.symbol,
              name: item.name,
              lot_size: item.lot_size,
              cmp: 0.0,
              current_percent: 0.0,
              next_percent: 0.0,
              far_percent: 0.0,
            };
          });
          setBootstrapData(mapped);
        }
      } catch (err) {
        console.error("Failed to load static bootstrap metadata:", err);
      } finally {
        setIsBootstrapLoading(false);
      }
    }
    
    async function fetchHistoricalStats() {
      try {
        const res = await fetch(`${API_URL}/api/historical-stats`);
        if (res.ok) {
          const stats = await res.json();
          setHistoricalStats(stats);
        }
      } catch (err) {
        console.error("Failed to load historical stats:", err);
      }
    }

    fetchBootstrap();
    fetchHistoricalStats();
  }, []);

  // Merge static bootstrap metadata with active live prices from WebSocket
  const mergedData = useMemo(() => {
    const merged = { ...bootstrapData };
    
    // Live WebSocket updates overwrite static placeholders
    Object.entries(wsData).forEach(([symbol, liveItem]) => {
      merged[symbol] = {
        ...merged[symbol],
        ...liveItem,
      };
    });
    
    return merged;
  }, [bootstrapData, wsData]);

  // Calculate live count statistics for the filter badges
  const filterCounts = useMemo(() => {
    const list = Object.values(mergedData).filter((item) => item.symbol !== "INDIAVIX");
    const counts = {
      all: list.length,
      premium: 0,
      discount: 0,
    };
    list.forEach((item) => {
      if (item.cmp > 0) {
        if (item.current_percent > 0) counts.premium++;
        if (item.current_percent < 0) counts.discount++;
      }
    });
    return counts;
  }, [mergedData]);

  // Apply quick active filters
  const filteredData = useMemo(() => {
    const list = Object.values(mergedData).filter((item) => item.symbol !== "INDIAVIX");
    let result = list;

    if (activeFilter === "premium") {
      result = list.filter((item) => item.cmp > 0 && item.current_percent > 0);
    } else if (activeFilter === "discount") {
      result = list.filter((item) => item.cmp > 0 && item.current_percent < 0);
    }

    // Convert back to Record dictionary mapping for virtualized component
    const mapped: Record<string, CompanyMarketData> = {};
    result.forEach((item) => {
      mapped[item.symbol] = item;
    });
    return mapped;
  }, [mergedData, activeFilter]);

  return (
    <div className="min-h-screen bg-[#07090e] text-slate-100 flex flex-col font-sans selection:bg-indigo-500/30">
      {/* Background gradients for premium glass look */}
      <div className="absolute top-0 left-1/4 w-[500px] h-[500px] bg-indigo-900/10 rounded-full blur-[120px] pointer-events-none" />
      <div className="absolute bottom-10 right-1/4 w-[400px] h-[400px] bg-emerald-950/10 rounded-full blur-[100px] pointer-events-none" />

      {/* Header */}
      <DashboardHeader
        searchQuery={searchQuery}
        setSearchQuery={setSearchQuery}
        status={status}
        lastUpdated={lastUpdated}
      />

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 md:px-6 py-6 flex flex-col gap-4">
        {isBootstrapLoading && Object.keys(mergedData).length === 0 ? (
          /* Initial full loading skeleton */
          <div className="flex-1 flex flex-col items-center justify-center min-h-[400px] bg-slate-950/40 border border-slate-900/80 rounded-xl">
            <div className="relative flex items-center justify-center mb-4">
              <span className="w-12 h-12 rounded-full border-2 border-indigo-500/20 border-t-indigo-400 animate-spin" />
            </div>
            <p className="text-sm text-slate-400 font-medium tracking-wide">
              Loading F&O Contract Metadata...
            </p>
          </div>
        ) : (
          /* Live virtualized stats & table */
          <>
            <StatsBanner data={mergedData} historicalStats={historicalStats || undefined} />
            <div className="flex flex-col gap-2 flex-1">
              <FilterGroup 
                activeFilter={activeFilter} 
                setActiveFilter={setActiveFilter} 
                counts={filterCounts} 
              />
              <FoTable data={filteredData} searchQuery={searchQuery} />
            </div>
          </>
        )}
      </main>
    </div>
  );
}
