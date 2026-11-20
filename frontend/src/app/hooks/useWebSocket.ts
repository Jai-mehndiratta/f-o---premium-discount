import { useEffect, useRef, useState, useCallback } from "react";

export interface CompanyMarketData {
  symbol: string;
  name: string;
  lot_size: number;
  cmp: number;
  current_bid_percent: number;
  current_ask_percent: number;
  next_bid_percent: number;
  next_ask_percent: number;
  far_bid_percent: number;
  far_ask_percent: number;
  next_bid_available?: boolean;
  next_ask_available?: boolean;
  far_bid_available?: boolean;
  far_ask_available?: boolean;
  current_future_bid?: number;
  current_percent?: number;
  next_percent?: number;
  far_percent?: number;
}

export type ConnectionStatus = "connecting" | "connected" | "disconnected" | "reconnecting";

export function useWebSocket(url: string = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws") {
  const [data, setData] = useState<Record<string, CompanyMarketData>>({});
  const [status, setStatus] = useState<ConnectionStatus>("disconnected");
  const [lastUpdated, setLastUpdated] = useState<number | null>(null);
  
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectAttemptsRef = useRef<number>(0);
  const pingIntervalRef = useRef<NodeJS.Timeout | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  const connect = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.close();
    }

    setStatus(reconnectAttemptsRef.current > 0 ? "reconnecting" : "connecting");
    console.log(`Connecting to WebSocket at ${url}...`);

    try {
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        console.log("WebSocket connected successfully.");
        setStatus("connected");
        reconnectAttemptsRef.current = 0; // reset reconnect attempts
        
        // Start heartbeat ping loop
        if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);
        pingIntervalRef.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, 15000); // 15 seconds ping
      };

      ws.onmessage = (event) => {
        if (event.data === "pong") {
          return;
        }

        try {
          const message = JSON.parse(event.data);
          const timestamp = message.timestamp * 1000; // convert to ms
          
          if (message.type === "snapshot") {
            setData(message.data);
            setLastUpdated(timestamp);
          } else if (message.type === "delta") {
            setData((prev) => {
              const updated = { ...prev };
              let hasChanges = false;
              
              Object.entries(message.data).forEach(([symbol, deltaFields]) => {
                if (updated[symbol]) {
                  updated[symbol] = {
                    ...updated[symbol],
                    ...(deltaFields as Partial<CompanyMarketData>),
                  };
                  hasChanges = true;
                } else {
                  // If symbol not yet in state, initialize it with deltaFields
                  // (Usually snapshot covers all, but this is a defensive fallback)
                  updated[symbol] = deltaFields as CompanyMarketData;
                  hasChanges = true;
                }
              });
              
              return hasChanges ? updated : prev;
            });
            setLastUpdated(timestamp);
          }
        } catch (err) {
          console.error("Failed to parse WebSocket message:", err);
        }
      };

      ws.onclose = (event) => {
        console.log(`WebSocket closed: Code=${event.code}, Reason=${event.reason}`);
        setStatus("disconnected");
        cleanupHeartbeat();
        
        // Attempt reconnection with exponential backoff
        const attempts = reconnectAttemptsRef.current;
        if (attempts < 10) {
          const backoffTime = Math.min(1000 * Math.pow(2, attempts), 30000); // max 30s
          reconnectAttemptsRef.current += 1;
          
          console.log(`Reconnecting in ${(backoffTime / 1000).toFixed(1)} seconds...`);
          if (reconnectTimeoutRef.current) clearTimeout(reconnectTimeoutRef.current);
          reconnectTimeoutRef.current = setTimeout(() => {
            connect();
          }, backoffTime);
        } else {
          console.error("Max WebSocket reconnection attempts reached.");
        }
      };

      ws.onerror = (err) => {
        console.error("WebSocket encountered error:", err);
        ws.close();
      };

    } catch (error) {
      console.error("Error creating WebSocket client:", error);
      setStatus("disconnected");
    }
  }, [url]);

  const cleanupHeartbeat = () => {
    if (pingIntervalRef.current) {
      clearInterval(pingIntervalRef.current);
      pingIntervalRef.current = null;
    }
  };

  useEffect(() => {
    connect();

    return () => {
      cleanupHeartbeat();
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [connect]);

  return { data, status, lastUpdated };
}
