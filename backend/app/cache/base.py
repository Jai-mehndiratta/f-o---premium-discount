from abc import ABC, abstractmethod
from typing import Dict, Optional, List, Any

class BaseCache(ABC):
    """
    Abstract interface for Cache implementations.
    This facilitates swapping out the in-memory dict cache with Redis
    or another cache server without affecting any business logic.
    """
    
    @abstractmethod
    async def initialize(self, static_companies: List[Any]) -> None:
        """
        Populate the cache with static F&O contracts.
        Each item in static_companies must contain: symbol, name, and lot_size.
        """
        pass

    @abstractmethod
    async def update_prices(
        self, 
        symbol: str, 
        spot: float, 
        current_future: float, 
        next_future: float, 
        far_future: float
    ) -> Optional[Dict[str, Any]]:
        """
        Update the spot and future prices for a symbol, recalculate
        the premium/discount percentages, and write to cache.
        Returns the updated record.
        """
        pass

    @abstractmethod
    async def get_snapshot(self) -> Dict[str, Dict[str, Any]]:
        """
        Retrieve a snapshot of the entire cache.
        """
        pass

    @abstractmethod
    async def get_symbol_data(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve cached data for a single symbol.
        """
        pass
