from abc import ABC, abstractmethod
from typing import Callable, Coroutine, List

# Type definition for tick handler callbacks:
# (symbol, spot_price, current_bid, current_ask, next_bid, next_ask, far_bid, far_ask)
TickCallback = Callable[[str, float, float, float, float, float, float, float], Coroutine[None, None, None]]

class BaseBrokerClient(ABC):
    """
    Abstract interface for Broker integrations.
    Any broker connection wrapper (e.g., Zerodha Kite, Fyers, Dhan)
    must implement these lifecycle, subscription, and event-routing hooks.
    """
    
    @abstractmethod
    async def connect(self) -> None:
        """
        Connect to the broker API and establish WebSocket connections.
        Should manage internal reconnection routines and state indicators.
        """
        pass
        
    @abstractmethod
    async def disconnect(self) -> None:
        """
        Gracefully terminate the connection.
        """
        pass
        
    @abstractmethod
    async def subscribe(self, symbols: List[str]) -> None:
        """
        Subscribe to spot and futures prices for the given symbols.
        The client wrapper must resolve each symbol (underlying asset) to:
        - Spot instrument
        - Current Month Future
        - Next Month Future
        - Far Month Future
        and subscribe to the broker stream for all four contracts.
        """
        pass
        
    @abstractmethod
    async def unsubscribe(self, symbols: List[str]) -> None:
        """
        Unsubscribe from the given symbols.
        """
        pass
        
    @abstractmethod
    def register_tick_callback(self, callback: TickCallback) -> None:
        """
        Registers a callback triggered on every price packet update.
        """
        pass
