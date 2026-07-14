import asyncio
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
                    "current_percent": 0.0,
                    "next_percent": 0.0,
                    "far_percent": 0.0
                }
            logger.info(f"InMemoryCache seeded with {len(self._cache)} static F&O metadata rows.")

    async def update_prices(
        self, 
        symbol: str, 
        spot: float, 
        current_future: float, 
        next_future: float, 
        far_future: float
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
            
            # Formula: ((Future - Spot) / Spot) * 100 (for non-index symbols)
            if spot > 0:
                if symbol == "INDIAVIX":
                    item["current_percent"] = 0.0
                    item["next_percent"] = 0.0
                    item["far_percent"] = 0.0
                else:
                    item["current_percent"] = round(((current_future - spot) / spot) * 100, 4)
                    item["next_percent"] = round(((next_future - spot) / spot) * 100, 4)
                    item["far_percent"] = round(((far_future - spot) / spot) * 100, 4)
            else:
                item["current_percent"] = 0.0
                item["next_percent"] = 0.0
                item["far_percent"] = 0.0
                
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
