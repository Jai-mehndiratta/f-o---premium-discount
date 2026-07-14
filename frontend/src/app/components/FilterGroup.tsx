import React from "react";

export type FilterType = "all";

interface FilterGroupProps {
  activeFilter: FilterType;
  setActiveFilter: (filter: FilterType) => void;
  counts: {
    all: number;
  };
}

export default function FilterGroup({ activeFilter, setActiveFilter, counts }: FilterGroupProps) {
  return (
    <div className="flex flex-wrap gap-2 w-full mb-2 select-none">
      <button
        onClick={() => setActiveFilter("all")}
        className={`px-3 py-1.5 rounded-lg border text-xs font-semibold tracking-wide cursor-pointer transition-all duration-200 flex items-center gap-2 bg-indigo-500 text-white border-indigo-500 shadow-[0_0_12px_rgba(99,102,241,0.4)]`}
      >
        <span>All Contracts</span>
        <span className="text-[10px] px-1.5 py-0.2 rounded font-mono bg-black/15 text-current font-bold">
          {counts.all}
        </span>
      </button>
    </div>
  );
}
