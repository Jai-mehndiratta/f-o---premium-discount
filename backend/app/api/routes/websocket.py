import asyncio
import json
import time
from typing import Dict, Set, Any, Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
from app.config import settings
from app.cache.base import BaseCache
from app.api.dependencies import get_cache
from app.utils.logger import setup_logger

logger = setup_logger("api_websocket")
router = APIRouter()

class WebSocketManager:
    """
    Manages frontend WebSocket connections and broadcasts diff-based updates.
    Calculates deltas individually for each client based on their last sent state.
    """
    
    def __init__(self, cache: BaseCache):
        self.cache = cache
        self.active_connections: Set[WebSocket] = set()
        self._client_states: Dict[WebSocket, Dict[str, Dict[str, Any]]] = {}
        self._lock = asyncio.Lock()
        self._broadcast_task: Optional[asyncio.Task] = None
        self._is_running = False

    async def start(self) -> None:
        """Starts the background throttled diff broadcaster."""
        if self._is_running:
            return
        self._is_running = True
        self._broadcast_task = asyncio.create_task(self._broadcast_loop())
        logger.info("WebSocket Manager broadcast loop started.")

    async def stop(self) -> None:
        """Disconnects all client WebSockets and stops the loop."""
        self._is_running = False
        if self._broadcast_task:
            self._broadcast_task.cancel()
            try:
                await self._broadcast_task
            except asyncio.CancelledError:
                pass
            self._broadcast_task = None
            
        async with self._lock:
            for ws in list(self.active_connections):
                try:
                    await ws.close()
                except Exception:
                    pass
            self.active_connections.clear()
            self._client_states.clear()
        logger.info("WebSocket Manager stopped.")

    async def connect(self, websocket: WebSocket) -> None:
        """Accepts a client WebSocket, sends a full snapshot, and registers it."""
        await websocket.accept()

        # Fetch snapshot outside the lock (cache has its own lock)
        snapshot = await self.cache.get_snapshot()

        payload = {
            "type": "snapshot",
            "timestamp": time.time(),
            "data": snapshot,
        }

        async with self._lock:
            self.active_connections.add(websocket)
            self._client_states[websocket] = {}

            # Seed client last-sent state so the first delta is a true diff
            client_state = {}
            for symbol, val in snapshot.items():
                client_state[symbol] = {
                    "cmp": val["cmp"],
                    "current_future_bid": val.get("current_future_bid", 0.0),
                    "current_bid_percent": val["current_bid_percent"],
                    "current_ask_percent": val["current_ask_percent"],
                    "next_bid_percent": val["next_bid_percent"],
                    "next_ask_percent": val["next_ask_percent"],
                    "far_bid_percent": val["far_bid_percent"],
                    "far_ask_percent": val["far_ask_percent"],
                    "next_bid_available": val.get("next_bid_available", False),
                    "next_ask_available": val.get("next_ask_available", False),
                    "far_bid_available": val.get("far_bid_available", False),
                    "far_ask_available": val.get("far_ask_available", False),
                }
            self._client_states[websocket] = client_state

        await websocket.send_text(json.dumps(payload))
        logger.info(f"Client WS connected. Active clients: {len(self.active_connections)}")

    async def disconnect(self, websocket: WebSocket) -> None:
        """Unregisters client connection."""
        async with self._lock:
            self.active_connections.discard(websocket)
            self._client_states.pop(websocket, None)
            logger.info(f"Client WS disconnected. Active clients: {len(self.active_connections)}")

    async def _broadcast_loop(self) -> None:
        """
        Background loop pushing delta updates to all connected clients concurrently.
        Each client receives only the fields that changed since its last update.
        Uses asyncio.gather to avoid head-of-line blocking across clients,
        so 50+ concurrent viewers don't delay each other.
        """
        while self._is_running:
            try:
                await asyncio.sleep(settings.WS_PUSH_INTERVAL)

                if not self.active_connections:
                    continue

                # Fetch fresh snapshot from Cache Layer (shared across all clients)
                current_snapshot = await self.cache.get_snapshot()

                async with self._lock:
                    connections = list(self.active_connections)

                async def _send_to_client(ws: WebSocket) -> None:
                    """Compute diff for one client, send delta, and update its state."""
                    try:
                        async with self._lock:
                            last_state = dict(self._client_states.get(ws, {}))

                        delta: Dict[str, Dict[str, Any]] = {}

                        for symbol, current_data in current_snapshot.items():
                            last_data = last_state.get(symbol)

                            if not last_data:
                                # First time this symbol is sent to this client
                                delta[symbol] = {
                                    "cmp": current_data["cmp"],
                                    "current_future_bid": current_data.get("current_future_bid", 0.0),
                                    "current_bid_percent": current_data["current_bid_percent"],
                                    "current_ask_percent": current_data["current_ask_percent"],
                                    "next_bid_percent": current_data["next_bid_percent"],
                                    "next_ask_percent": current_data["next_ask_percent"],
                                    "far_bid_percent": current_data["far_bid_percent"],
                                    "far_ask_percent": current_data["far_ask_percent"],
                                    "next_bid_available": current_data.get("next_bid_available", False),
                                    "next_ask_available": current_data.get("next_ask_available", False),
                                    "far_bid_available": current_data.get("far_bid_available", False),
                                    "far_ask_available": current_data.get("far_ask_available", False),
                                }
                            else:
                                # Only include fields whose values actually changed
                                changed_fields = {}
                                for key in (
                                    "cmp", 
                                    "current_future_bid",
                                    "current_bid_percent", 
                                    "current_ask_percent", 
                                    "next_bid_percent", 
                                    "next_ask_percent", 
                                    "far_bid_percent", 
                                    "far_ask_percent",
                                    "next_bid_available",
                                    "next_ask_available",
                                    "far_bid_available",
                                    "far_ask_available"
                                ):
                                    if current_data[key] != last_data.get(key):
                                        changed_fields[key] = current_data[key]
                                if changed_fields:
                                    delta[symbol] = changed_fields

                        # Only send if there are changes to push
                        if delta:
                            payload = {
                                "type": "delta",
                                "timestamp": time.time(),
                                "data": delta,
                            }
                            await ws.send_text(json.dumps(payload))

                            # Persist updated state under the lock
                            async with self._lock:
                                state = self._client_states.get(ws, {})
                                for symbol, fields in delta.items():
                                    if symbol not in state:
                                        state[symbol] = {}
                                    state[symbol].update(fields)
                                self._client_states[ws] = state

                    except (WebSocketDisconnect, ConnectionResetError):
                        await self.disconnect(ws)
                    except Exception as e:
                        logger.error(f"Error broadcasting diff to client: {e}")

                # Fire all client sends concurrently — no head-of-line blocking
                await asyncio.gather(
                    *[_send_to_client(ws) for ws in connections],
                    return_exceptions=True,
                )

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"WebSocket broadcast loop error: {e}", exc_info=True)

# Instantiate the singleton WebSocketManager using the base Cache singleton
ws_manager = WebSocketManager(cache=get_cache())

@router.websocket("/ws")
async def websocket_route(websocket: WebSocket):
    """
    WebSocket route endpoint. Handshakes, registers, and listens for client heartbeats.
    """
    await ws_manager.connect(websocket)
    try:
        while True:
            # Client heartbeats ("ping" -> "pong") to maintain proxy connections
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"Error in client WebSocket connection: {e}")
    finally:
        await ws_manager.disconnect(websocket)
