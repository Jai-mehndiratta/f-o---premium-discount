import asyncio
import time
from typing import Dict, List, Optional, Any
from app.cache.base import BaseCache
from app.utils.logger import setup_logger

logger = setup_logger("in_memory_cache")

class InMemoryCache(BaseCache):
    """
    Thread-safe, asyncio-safe in-memory cache implementation of BaseCache.
    Calculates premiums/discounts on the fly as ticks update.
    """

    def __init__(self):
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._last_updated: Dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def initialize(self, static_companies: List[Any]) -> None:
        """
        Populates cache with bootstrap list.
        """
        async with self._lock:
            self._cache.clear()
            for record in static_companies:
                symbol = record.symbol.upper()
                self._cache[symbol] = {
                    "symbol": symbol,
                    "name": record.name,
                    "lot_size": record.lot_size,
                    "cmp": 0.0,
                    "current_future_bid": 0.0,
                    "current_bid_percent": 0.0,
                    "current_ask_percent": 0.0,
                    "next_bid_percent": 0.0,
                    "next_ask_percent": 0.0,
                    "far_bid_percent": 0.0,
                    "far_ask_percent": 0.0,
                    # Availability flags let the UI distinguish a genuine 0.00%
                    # premium from an expiry whose quotes haven't arrived.
                    "next_bid_available": False,
                    "next_ask_available": False,
                    "far_bid_available": False,
                    "far_ask_available": False
                }
            logger.info(f"InMemoryCache seeded with {len(self._cache)} static F&O metadata rows.")
            
    async def update_prices(
        self, 
        symbol: str, 
        spot: float, 
        current_bid: float, 
        current_ask: float, 
        next_bid: float, 
        next_ask: float, 
        far_bid: float, 
        far_ask: float
    ) -> Optional[Dict[str, Any]]:
        """
        Updates spot/future values and computes relative percentages.
        """
        symbol = symbol.upper()
        async with self._lock:
            if symbol not in self._cache:
                return None
                
            item = self._cache[symbol]
            item["cmp"] = spot
            self._last_updated[symbol] = time.monotonic()

            # Formula: ((Future - Spot) / Spot) * 100 (for non-index symbols)
            if spot > 0:
                if symbol == "INDIAVIX":
                    item["current_future_bid"] = 0.0
                    item["current_bid_percent"] = 0.0
                    item["current_ask_percent"] = 0.0
                    item["next_bid_percent"] = 0.0
                    item["next_ask_percent"] = 0.0
                    item["far_bid_percent"] = 0.0
                    item["far_ask_percent"] = 0.0
                    item["next_bid_available"] = False
                    item["next_ask_available"] = False
                    item["far_bid_available"] = False
                    item["far_ask_available"] = False
                else:
                    item["current_future_bid"] = current_bid
                    item["current_bid_percent"] = round(((current_bid - spot) / spot) * 100, 4) if current_bid > 0 else 0.0
                    item["current_ask_percent"] = round(((current_ask - spot) / spot) * 100, 4) if current_ask > 0 else 0.0
                    item["next_bid_percent"]    = round(((next_bid    - spot) / spot) * 100, 4) if next_bid    > 0 else 0.0
                    item["next_ask_percent"]    = round(((next_ask    - spot) / spot) * 100, 4) if next_ask    > 0 else 0.0
                    item["far_bid_percent"]     = round(((far_bid     - spot) / spot) * 100, 4) if far_bid     > 0 else 0.0
                    item["far_ask_percent"]     = round(((far_ask     - spot) / spot) * 100, 4) if far_ask     > 0 else 0.0
                    item["next_bid_available"]  = next_bid > 0
                    item["next_ask_available"]  = next_ask > 0
                    item["far_bid_available"]   = far_bid > 0
                    item["far_ask_available"]   = far_ask > 0
            else:
                item["current_future_bid"] = 0.0
                item["current_bid_percent"] = 0.0
                item["current_ask_percent"] = 0.0
                item["next_bid_percent"] = 0.0
                item["next_ask_percent"] = 0.0
                item["far_bid_percent"] = 0.0
                item["far_ask_percent"] = 0.0
                item["next_bid_available"] = False
                item["next_ask_available"] = False
                item["far_bid_available"] = False
                item["far_ask_available"] = False
                
            self._cache[symbol] = item
            return dict(item)

    async def get_snapshot(self) -> Dict[str, Dict[str, Any]]:
        """
        Returns a copy of the current state dict.
        """
        async with self._lock:
            return {k: dict(v) for k, v in self._cache.items()}

    async def get_symbol_data(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Returns a copy of the symbol record if present.
        """
        symbol = symbol.upper()
        async with self._lock:
            record = self._cache.get(symbol)
            return dict(record) if record else None

    async def get_stale_symbols(self, threshold_seconds: float = 60.0) -> List[str]:
        """
        Return a list of symbols whose data has not been updated within
        threshold_seconds, or that still have cmp == 0 (never ticked).
        """
        now = time.monotonic()
        async with self._lock:
            stale = []
            for symbol, item in self._cache.items():
                if item.get("cmp", 0.0) == 0.0:
                    stale.append(symbol)
                elif symbol in self._last_updated:
                    age = now - self._last_updated[symbol]
                    if age > threshold_seconds:
                        stale.append(symbol)
                else:
                    # Never updated — consider stale
                    stale.append(symbol)
            return stale
