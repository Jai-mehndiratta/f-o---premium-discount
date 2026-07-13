import React from "react";

export type FilterType = "all" | "premium" | "discount" | "large_lots";

interface FilterGroupProps {
  activeFilter: FilterType;
  setActiveFilter: (filter: FilterType) => void;
  counts: {
    all: number;
    premium: number;
    discount: number;
    large_lots: number;
  };
}

export default function FilterGroup({ activeFilter, setActiveFilter, counts }: FilterGroupProps) {
  const filters: { id: FilterType; label: string; color: string }[] = [
    { id: "all", label: "All Contracts", color: "border-indigo-500/30 text-indigo-400 bg-indigo-500/5 hover:bg-indigo-500/10" },
    { id: "premium", label: "Premium Only", color: "border-emerald-500/30 text-emerald-400 bg-emerald-500/5 hover:bg-emerald-500/10" },
    { id: "discount", label: "Discount Only", color: "border-rose-500/30 text-rose-400 bg-rose-500/5 hover:bg-rose-500/10" },
    { id: "large_lots", label: "Large Lots (≥ 1,000)", color: "border-amber-500/30 text-amber-400 bg-amber-500/5 hover:bg-amber-500/10" },
  ];

  return (
    <div className="flex flex-wrap gap-2 w-full mb-3 select-none">
      {filters.map((f) => {
        const isActive = activeFilter === f.id;
        const count = counts[f.id];
        
        let activeClass = "";
        if (isActive) {
          if (f.id === "all") activeClass = "bg-indigo-500 text-white border-indigo-500 shadow-[0_0_12px_rgba(99,102,241,0.4)]";
          else if (f.id === "premium") activeClass = "bg-emerald-500 text-slate-950 border-emerald-500 font-bold shadow-[0_0_12px_rgba(16,185,129,0.4)]";
          else if (f.id === "discount") activeClass = "bg-rose-500 text-white border-rose-500 shadow-[0_0_12px_rgba(239,68,68,0.4)]";
          else if (f.id === "large_lots") activeClass = "bg-amber-500 text-slate-950 border-amber-500 font-bold shadow-[0_0_12px_rgba(245,158,11,0.4)]";
        }

        return (
          <button
            key={f.id}
            onClick={() => setActiveFilter(f.id)}
            className={`px-3 py-1.5 rounded-lg border text-xs font-semibold tracking-wide cursor-pointer transition-all duration-200 flex items-center gap-2 ${
              isActive ? activeClass : `bg-slate-950/20 text-slate-400 border-slate-800 hover:text-slate-200 ${f.color.split(" ").slice(-1)[0]}`
            }`}
          >
            <span>{f.label}</span>
            <span className={`text-[10px] px-1.5 py-0.2 rounded font-mono ${isActive ? "bg-black/15 text-current font-bold" : "bg-slate-900 text-slate-500"}`}>
              {count}
            </span>
          </button>
        );
      })}
    </div>
  );
}
