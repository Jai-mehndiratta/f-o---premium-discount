import React, { useMemo, useState, useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { CompanyMarketData } from "../hooks/useWebSocket";

interface FoTableProps {
  data: Record<string, CompanyMarketData>;
  searchQuery: string;
}

type SortField = "symbol" | "name" | "cmp" | "lot_size" | "current_bid_percent" | "current_ask_percent" | "next_bid_percent" | "next_ask_percent" | "far_bid_percent" | "far_ask_percent";
type SortOrder = "asc" | "desc";

export default function FoTable({ data, searchQuery }: FoTableProps) {
  const [sortField, setSortField] = useState<SortField>("current_bid_percent");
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
    estimateSize: () => 48,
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

  const gridTemplate = "40px 100px minmax(130px, 1.5fr) 100px 75px 1fr 1fr 1fr 1fr 1fr 1fr";

  return (
    <div className="w-full bg-slate-950/40 border border-slate-800/80 rounded-xl overflow-hidden shadow-2xl backdrop-blur-sm flex flex-col h-[calc(100vh-140px)]">
      {/* Header */}
      <div 
        className="bg-slate-900/90 border-b border-slate-800 text-[10px] sm:text-xs font-semibold tracking-wider text-slate-400 uppercase select-none px-4 py-3.5"
        style={{ display: "grid", gridTemplateColumns: gridTemplate, gap: "12px", alignItems: "center" }}
      >
        <div className="text-left">
          #
        </div>
        <button
          onClick={() => handleSort("symbol")}
          className="flex items-center text-left hover:text-slate-200 transition-colors focus:outline-none"
        >
          Symbol {renderSortIndicator("symbol")}
        </button>
        <button
          onClick={() => handleSort("name")}
          className="flex items-center text-left hover:text-slate-200 transition-colors focus:outline-none"
        >
          Company {renderSortIndicator("name")}
        </button>
        <button
          onClick={() => handleSort("cmp")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          CMP {renderSortIndicator("cmp")}
        </button>
        <button
          onClick={() => handleSort("lot_size")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Lot {renderSortIndicator("lot_size")}
        </button>
        <button
          onClick={() => handleSort("current_bid_percent")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Cur Bid % {renderSortIndicator("current_bid_percent")}
        </button>
        <button
          onClick={() => handleSort("current_ask_percent")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Cur Ask % {renderSortIndicator("current_ask_percent")}
        </button>
        <button
          onClick={() => handleSort("next_bid_percent")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Nxt Bid % {renderSortIndicator("next_bid_percent")}
        </button>
        <button
          onClick={() => handleSort("next_ask_percent")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Nxt Ask % {renderSortIndicator("next_ask_percent")}
        </button>
        <button
          onClick={() => handleSort("far_bid_percent")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Far Bid % {renderSortIndicator("far_bid_percent")}
        </button>
        <button
          onClick={() => handleSort("far_ask_percent")}
          className="flex items-center justify-end hover:text-slate-200 transition-colors focus:outline-none"
        >
          Far Ask % {renderSortIndicator("far_ask_percent")}
        </button>
      </div>

      {/* Body */}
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
              const curBid = formatPercentage(item.current_bid_percent);
              const curAsk = formatPercentage(item.current_ask_percent);
              const nxtBid = formatPercentage(item.next_bid_percent);
              const nxtAsk = formatPercentage(item.next_ask_percent);
              const farBid = formatPercentage(item.far_bid_percent);
              const farAsk = formatPercentage(item.far_ask_percent);

              // Availability flags are sent by the backend. Fall back to a
              // non-zero percentage for compatibility with older payloads.
              const hasNxtBid = item.next_bid_available ?? item.next_bid_percent !== 0;
              const hasNxtAsk = item.next_ask_available ?? item.next_ask_percent !== 0;
              const hasFarBid = item.far_bid_available ?? item.far_bid_percent !== 0;
              const hasFarAsk = item.far_ask_available ?? item.far_ask_percent !== 0;

              return (
                <div
                  key={item.symbol}
                  className="px-4 py-3 items-center border-b border-slate-900/80 hover:bg-slate-900/35 transition-colors absolute w-full left-0 top-0 text-xs sm:text-sm"
                  style={{
                    height: `${virtualRow.size}px`,
                    transform: `translateY(${virtualRow.start}px)`,
                    display: "grid",
                    gridTemplateColumns: gridTemplate,
                    gap: "12px",
                    alignItems: "center"
                  }}
                >
                  {/* S.No */}
                  <div className="text-left font-mono text-slate-500">
                    {virtualRow.index + 1}
                  </div>

                  {/* Symbol */}
                  <div className="text-left font-bold text-slate-200 font-mono truncate pr-1">
                    {item.symbol}
                  </div>

                  {/* Company Name */}
                  <div className="text-left text-slate-400 text-xs truncate pr-2">
                    {item.name}
                  </div>

                  {/* CMP */}
                  <div className="text-right font-mono font-semibold text-slate-300">
                    {item.cmp > 0 ? item.cmp.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"}
                  </div>

                  {/* Lot Size */}
                  <div className="text-right font-mono text-slate-400">
                    {item.lot_size.toLocaleString("en-IN")}
                  </div>

                  {/* Current Month Bid % */}
                  <div className={`text-right ${curBid.colorClass}`}>
                    {item.cmp > 0 ? curBid.text : "—"}
                  </div>

                  {/* Current Month Ask % */}
                  <div className={`text-right ${curAsk.colorClass}`}>
                    {item.cmp > 0 ? curAsk.text : "—"}
                  </div>

                  {/* Next Month Bid % */}
                  <div className={`text-right ${nxtBid.colorClass}`}>
                    {item.cmp > 0 && hasNxtBid ? nxtBid.text : "—"}
                  </div>

                  {/* Next Month Ask % */}
                  <div className={`text-right ${nxtAsk.colorClass}`}>
                    {item.cmp > 0 && hasNxtAsk ? nxtAsk.text : "—"}
                  </div>

                  {/* Far Month Bid % */}
                  <div className={`text-right ${farBid.colorClass}`}>
                    {item.cmp > 0 && hasFarBid ? farBid.text : "—"}
                  </div>

                  {/* Far Month Ask % */}
                  <div className={`text-right ${farAsk.colorClass}`}>
                    {item.cmp > 0 && hasFarAsk ? farAsk.text : "—"}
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
