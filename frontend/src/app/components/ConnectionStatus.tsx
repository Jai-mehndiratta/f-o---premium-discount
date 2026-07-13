import React from "react";
import { ConnectionStatus as StatusType } from "../hooks/useWebSocket";

interface ConnectionStatusProps {
  status: StatusType;
}

export default function ConnectionStatus({ status }: ConnectionStatusProps) {
  const getStatusConfig = () => {
    switch (status) {
      case "connected":
        return {
          label: "Live Connected",
          badgeClass: "bg-emerald-950/50 text-emerald-400 border-emerald-500/30",
          dotClass: "bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.6)] animate-pulse",
        };
      case "reconnecting":
        return {
          label: "Reconnecting...",
          badgeClass: "bg-amber-950/50 text-amber-400 border-amber-500/30",
          dotClass: "bg-amber-500 shadow-[0_0_8px_rgba(245,158,11,0.6)] animate-bounce",
        };
      case "connecting":
        return {
          label: "Connecting...",
          badgeClass: "bg-blue-950/50 text-blue-400 border-blue-500/30",
          dotClass: "bg-blue-500 shadow-[0_0_8px_rgba(59,130,246,0.6)] animate-pulse",
        };
      case "disconnected":
      default:
        return {
          label: "Disconnected",
          badgeClass: "bg-rose-950/50 text-rose-400 border-rose-500/30",
          dotClass: "bg-rose-500 shadow-[0_0_8px_rgba(239,68,68,0.6)]",
        };
    }
  };

  const config = getStatusConfig();

  return (
    <div
      className={`inline-flex items-center gap-2.5 px-3 py-1.5 rounded-lg border text-xs font-semibold tracking-wider uppercase transition-all duration-300 ${config.badgeClass}`}
    >
      <span className={`h-2.5 w-2.5 rounded-full ${config.dotClass}`} />
      <span>{config.label}</span>
    </div>
  );
}
