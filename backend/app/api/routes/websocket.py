import asyncio
import json
import logging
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
        async with self._lock:
            self.active_connections.add(websocket)
            self._client_states[websocket] = {}
            
            # Send full initial snapshot immediately to build table layout
            snapshot = await self.cache.get_snapshot()
            
            payload = {
                "type": "snapshot",
                "timestamp": time.time(),
                "data": snapshot
            }
            await websocket.send_text(json.dumps(payload))
            
            # Seed client last sent state tracking
            client_state = {}
            for symbol, val in snapshot.items():
                client_state[symbol] = {
                    "cmp": val["cmp"],
                    "current_percent": val["current_percent"],
                    "next_percent": val["next_percent"],
                    "far_percent": val["far_percent"]
                }
            self._client_states[websocket] = client_state
            
            logger.info(f"Client WS connected. Active clients: {len(self.active_connections)}")

    async def disconnect(self, websocket: WebSocket) -> None:
        """Unregisters client connection."""
        async with self._lock:
            self.active_connections.discard(websocket)
            self._client_states.pop(websocket, None)
            logger.info(f"Client WS disconnected. Active clients: {len(self.active_connections)}")

    async def _broadcast_loop(self) -> None:
        """
        Background loop pushing delta updates to connected clients.
        Sends only changed fields for changed symbols since the client's last update.
        """
        while self._is_running:
            try:
                await asyncio.sleep(settings.WS_PUSH_INTERVAL)
                
                if not self.active_connections:
                    continue
                
                # Fetch fresh snapshot from Cache Layer
                current_snapshot = await self.cache.get_snapshot()
                
                async with self._lock:
                    connections = list(self.active_connections)
                    
                for ws in connections:
                    try:
                        last_state = self._client_states.get(ws, {})
                        delta = {}
                        
                        for symbol, current_data in current_snapshot.items():
                            last_data = last_state.get(symbol)
                            
                            if not last_data:
                                # First time pushing this symbol to client
                                delta[symbol] = {
                                    "cmp": current_data["cmp"],
                                    "current_percent": current_data["current_percent"],
                                    "next_percent": current_data["next_percent"],
                                    "far_percent": current_data["far_percent"]
                                }
                            else:
                                # Diff fields: only include keys that have changed values
                                changed_fields = {}
                                for key in ["cmp", "current_percent", "next_percent", "far_percent"]:
                                    if current_data[key] != last_data.get(key):
                                        changed_fields[key] = current_data[key]
                                
                                if changed_fields:
                                    delta[symbol] = changed_fields
                                    
                        # Only send if there are changes to push
                        if delta:
                            payload = {
                                "type": "delta",
                                "timestamp": time.time(),
                                "data": delta
                            }
                            await ws.send_text(json.dumps(payload))
                            
                            # Update client state tracking record
                            for symbol, fields in delta.items():
                                if symbol not in last_state:
                                    last_state[symbol] = {}
                                last_state[symbol].update(fields)
                            self._client_states[ws] = last_state
                            
                    except (WebSocketDisconnect, ConnectionResetError):
                        await self.disconnect(ws)
                    except Exception as e:
                        logger.error(f"Error broadcasting diff to client: {e}")
                        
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
