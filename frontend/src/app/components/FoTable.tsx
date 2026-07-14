import React, { useMemo, useState, useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { CompanyMarketData } from "../hooks/useWebSocket";

interface FoTableProps {
  data: Record<string, CompanyMarketData>;
  searchQuery: string;
}

type SortField = "symbol" | "name" | "cmp" | "lot_size" | "current_percent" | "next_percent" | "far_percent";
type SortOrder = "asc" | "desc";

export default function FoTable({ data, searchQuery }: FoTableProps) {
  const [sortField, setSortField] = useState<SortField>("current_percent");
  const [sortOrder, setSortOrder] = useState<SortOrder>("desc");
  const parentRef = useRef<HTMLDivElement>(null);

  // Convert dictionary data to array and apply search filter
  const filteredData = useMemo(() => {
    const list = Object.values(data);
    const query = searchQuery.trim().toLowerCase();
    
    if (!query) return list;
    
    return list.filter(
      (item) =>
        item.symbol.toLowerCase().includes(query) ||
        item.name.toLowerCase().includes(query)
    );
  }, [data, searchQuery]);

  // Apply sorting
  const sortedData = useMemo(() => {
    const sorted = [...filteredData];
    
    sorted.sort((a, b) => {
      let aVal = a[sortField];
      let bVal = b[sortField];
      
      // Handle string field fallback
      if (typeof aVal === "string") {
        aVal = aVal.toLowerCase();
        bVal = (bVal as string).toLowerCase();
      }
      
      if (aVal < bVal) return sortOrder === "asc" ? -1 : 1;
      if (aVal > bVal) return sortOrder === "asc" ? 1 : -1;
      return 0;
    });
    
    return sorted;
  }, [filteredData, sortField, sortOrder]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortField(field);
      setSortOrder("asc");
    }
  };

  // Virtualization setup
  const rowVirtualizer = useVirtualizer({
    count: sortedData.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 48, // 48px row height
    overscan: 10,
  });

  const formatPercentage = (val: number) => {
    const rounded = Number(val.toFixed(2));
    if (rounded === 0) {
      return {
        text: "0.00%",
        colorClass: "text-slate-400 font-mono",
      };
    } else if (rounded > 0) {
      return {
        text: `+${rounded.toFixed(2)}%`,
        colorClass: "text-emerald-400 font-bold font-mono",
      };
    } else {
      return {
        text: `${rounded.toFixed(2)}%`,
        colorClass: "text-rose-400 font-bold font-mono",
      };
    }
  };

  const renderSortIndicator = (field: SortField) => {
    if (sortField !== field) return <span className="text-slate-600 ml-1">↕</span>;
    return sortOrder === "asc" ? (
      <span className="text-indigo-400 ml-1">↑</span>
    ) : (
      <span className="text-indigo-400 ml-1">↓</span>
    );
  };

  return (
    <div className="w-full bg-slate-950/40 border border-slate-800/80 rounded-xl overflow-hidden shadow-2xl backdrop-blur-sm flex flex-col h-[calc(100vh-140px)]">
      {/* Header (Sticky Grid) */}
      <div className="grid grid-cols-12 bg-slate-900/90 border-b border-slate-800 text-xs font-semibold tracking-wider text-slate-400 uppercase select-none px-6 py-4">
        <div className="col-span-1 text-left">
          S.No
        </div>
        <button
          onClick={() => handleSort("symbol")}
          className="col-span-2 flex items-center text-left hover:text-slate-200 transition-colors focus:outline-none"
        >
          Company Name {renderSortIndicator("symbol")}
        </button>
        <button
          onClick={() => handleSort("cmp")}
          className="col-span-2 flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Spot Price (CMP) {renderSortIndicator("cmp")}
        </button>
        <button
          onClick={() => handleSort("lot_size")}
          className="col-span-1 flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Lot Size {renderSortIndicator("lot_size")}
        </button>
        <button
          onClick={() => handleSort("current_percent")}
          className="col-span-2 flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Current Month % {renderSortIndicator("current_percent")}
        </button>
        <button
          onClick={() => handleSort("next_percent")}
          className="col-span-2 flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Next Month % {renderSortIndicator("next_percent")}
        </button>
        <button
          onClick={() => handleSort("far_percent")}
          className="col-span-2 flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Far Month % {renderSortIndicator("far_percent")}
        </button>
      </div>

      {/* Body container (Scrollable parent for virtualization) */}
      <div
        ref={parentRef}
        className="flex-1 overflow-auto bg-slate-950/20 divide-y divide-slate-800/30"
      >
        {sortedData.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-48 text-slate-500 gap-2">
            <span className="text-lg">🔍</span>
            <span className="text-sm font-medium">No matching companies found</span>
          </div>
        ) : (
          <div
            className="w-full relative"
            style={{ height: `${rowVirtualizer.getTotalSize()}px` }}
          >
            {rowVirtualizer.getVirtualItems().map((virtualRow) => {
              const item = sortedData[virtualRow.index];
              const curPct = formatPercentage(item.current_percent);
              const nxtPct = formatPercentage(item.next_percent);
              const farPct = formatPercentage(item.far_percent);

              return (
                <div
                  key={item.symbol}
                  className="grid grid-cols-12 px-6 py-3 items-center border-b border-slate-900/80 hover:bg-slate-900/35 transition-colors absolute w-full left-0 top-0 text-sm"
                  style={{
                    height: `${virtualRow.size}px`,
                    transform: `translateY(${virtualRow.start}px)`,
                  }}
                >
                  {/* S.No */}
                  <div className="col-span-1 text-left font-mono text-slate-500">
                    {virtualRow.index + 1}
                  </div>

                  {/* Company Info */}
                  <div className="col-span-2 flex flex-col justify-center min-w-0 pr-2">
                    <span className="font-bold text-slate-200 tracking-wide font-mono truncate">
                      {item.symbol}
                    </span>
                    <span className="text-[10px] text-slate-500 font-medium truncate">
                      {item.name}
                    </span>
                  </div>

                  {/* Spot Price (CMP) */}
                  <div className="col-span-2 text-right font-mono font-semibold text-slate-300">
                    {item.cmp > 0 ? item.cmp.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"}
                  </div>

                  {/* Lot Size */}
                  <div className="col-span-1 text-right font-mono text-slate-400">
                    {item.lot_size.toLocaleString("en-IN")}
                  </div>

                  {/* Current Month Premium % */}
                  <div className={`col-span-2 text-right ${curPct.colorClass}`}>
                    {item.cmp > 0 ? curPct.text : "—"}
                  </div>

                  {/* Next Month Premium % */}
                  <div className={`col-span-2 text-right ${nxtPct.colorClass}`}>
                    {item.cmp > 0 ? nxtPct.text : "—"}
                  </div>

                  {/* Far Month Premium % */}
                  <div className={`col-span-2 text-right ${farPct.colorClass}`}>
                    {item.cmp > 0 ? farPct.text : "—"}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
