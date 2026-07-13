import logging
from typing import List, Optional
from app.broker.base import BaseBrokerClient, TickCallback

logger = logging.getLogger("dummy_broker")

class DummyBrokerClient(BaseBrokerClient):
    """
    A placeholder dummy broker client that prints warnings.
    Used when no real broker integration (Kite/Fyers) is configured.
    """
    
    def __init__(self):
        self.tick_callback: Optional[TickCallback] = None
        self.subscribed_symbols: List[str] = []
        self.is_connected = False

    def register_tick_callback(self, callback: TickCallback) -> None:
        self.tick_callback = callback

    async def connect(self) -> None:
        logger.warning(
            "Running with DummyBrokerClient. "
            "To stream real market data, implement the BaseBrokerClient interface "
            "for your broker (Kite, Fyers, etc.) and configure it in your settings."
        )
        self.is_connected = True

    async def disconnect(self) -> None:
        self.is_connected = False
        logger.info("DummyBrokerClient disconnected.")

    async def subscribe(self, symbols: List[str]) -> None:
        self.subscribed_symbols.extend(symbols)
        logger.info(f"DummyBrokerClient subscribed symbols (no feed active): {symbols}")

    async def unsubscribe(self, symbols: List[str]) -> None:
        for s in symbols:
            if s in self.subscribed_symbols:
                self.subscribed_symbols.remove(s)
        logger.info(f"DummyBrokerClient unsubscribed from symbols: {symbols}")
