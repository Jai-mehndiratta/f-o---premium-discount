import React, { useState, useEffect } from "react";
import ConnectionStatus from "./ConnectionStatus";
import { ConnectionStatus as StatusType } from "../hooks/useWebSocket";

interface DashboardHeaderProps {
  searchQuery: string;
  setSearchQuery: (val: string) => void;
  status: StatusType;
  lastUpdated: number | null;
}

// Helper to calculate the next F&O Expiry Date (last Tuesday of the month)
export function getNextExpiryDate(): Date {
  const now = new Date();
  let year = now.getFullYear();
  let month = now.getMonth(); // 0-11

  const getLastTuesday = (y: number, m: number): Date => {
    // 0th day of next month is the last day of month m
    const date = new Date(y, m + 1, 0);
    while (date.getDay() !== 2) { // 2 = Tuesday
      date.setDate(date.getDate() - 1);
    }
    // Set to NSE closing hours (3:30 PM IST)
    date.setHours(15, 30, 0, 0);
    return date;
  };

  let expiry = getLastTuesday(year, month);
  if (now > expiry) {
    month += 1;
    if (month > 11) {
      month = 0;
      year += 1;
    }
    expiry = getLastTuesday(year, month);
  }
  return expiry;
}

// Calculate calendar days remaining until expiry
export function getDaysToExpiry(): number {
  const now = new Date();
  const expiry = getNextExpiryDate();
  const diffMs = expiry.getTime() - now.getTime();
  return Math.ceil(diffMs / (1000 * 60 * 60 * 24));
}

export default function DashboardHeader({
  searchQuery,
  setSearchQuery,
  status,
  lastUpdated,
}: DashboardHeaderProps) {
  const [timeLeft, setTimeLeft] = useState<string>("Calculating...");

  useEffect(() => {
    const expiry = getNextExpiryDate();

    const updateTimer = () => {
      const now = new Date().getTime();
      const diff = expiry.getTime() - now;

      if (diff <= 0) {
        setTimeLeft("EXPIRED");
        return;
      }

      const days = Math.floor(diff / (1000 * 60 * 60 * 24));
      const hours = Math.floor((diff % (1000 * 60 * 60 * 24)) / (1000 * 60 * 60));
      const minutes = Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60));
      const seconds = Math.floor((diff % (1000 * 60)) / 1000);

      const parts = [];
      if (days > 0) parts.push(`${days}d`);
      parts.push(`${hours.toString().padStart(2, "0")}h`);
      parts.push(`${minutes.toString().padStart(2, "0")}m`);
      parts.push(`${seconds.toString().padStart(2, "0")}s`);

      setTimeLeft(parts.join(" "));
    };

    updateTimer();
    const interval = setInterval(updateTimer, 1000);

    return () => clearInterval(interval);
  }, []);

  const formatLastUpdated = () => {
    if (!lastUpdated) return "Never";
    const date = new Date(lastUpdated);
    return date.toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' }) + 
           "." + String(date.getMilliseconds()).padStart(3, '0');
  };

  return (
    <header className="w-full bg-slate-950/70 backdrop-blur-md border-b border-slate-800/80 px-3 py-4 sticky top-0 z-50 flex flex-col md:flex-row md:items-center md:justify-between gap-3">
      {/* Title */}
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-3">
          <h1 className="text-xl md:text-2xl font-bold text-transparent bg-clip-text bg-gradient-to-r from-slate-100 via-slate-200 to-indigo-400">
            F&O PREMIUM & DISCOUNT
          </h1>
          <span className="text-[10px] font-bold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 px-2 py-0.5 rounded uppercase tracking-wider">
            NSE India
          </span>
        </div>
        <p className="text-xs text-slate-400 tracking-wide">
          Real-time Futures Premium / Discount percentages. Values update dynamically.
        </p>
      </div>

      {/* Controls & Status Info */}
      <div className="flex flex-wrap items-center gap-4 md:self-end">
        {/* Expiry Countdown */}
        <div className="flex flex-col text-right text-[10px] font-mono text-slate-400 border-r border-slate-800 pr-4 py-0.5">
          <span className="text-[8px] uppercase tracking-wider text-slate-500">Expiry Countdown</span>
          <span className="font-semibold text-indigo-400">{timeLeft}</span>
        </div>

        {/* Search */}
        <div className="relative min-w-[240px] flex-1 md:flex-initial">
          <input
            type="text"
            placeholder="Search symbol or company..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-slate-900/90 text-slate-100 placeholder-slate-500 text-sm border border-slate-800 rounded-lg px-4 py-2 focus:outline-none focus:border-indigo-500/50 focus:ring-1 focus:ring-indigo-500/30 transition-all"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery("")}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300 text-xs"
            >
              Clear
            </button>
          )}
        </div>

        {/* Timestamp */}
        <div className="hidden sm:flex flex-col text-right text-[10px] font-mono text-slate-400 border-l border-slate-800 pl-4 py-0.5">
          <span className="text-[8px] uppercase tracking-wider text-slate-500">Last Broadcast</span>
          <span className="font-semibold text-slate-300">{formatLastUpdated()}</span>
        </div>

        {/* Status Indicator */}
        <ConnectionStatus status={status} />
      </div>
    </header>
  );
}
