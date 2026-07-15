from sqlalchemy import func
from sqlalchemy.orm import sessionmaker
from app.broker.base import BaseBrokerClient
from app.cache.base import BaseCache
from app.db.models import Company, LotSize
from app.utils.logger import setup_logger

logger = setup_logger("market_data_service")

class MarketDataService:
    """
    Market Data Layer Service.
    Coordinates incoming broker ticks and caches calculated values.
    Uses constructor Dependency Injection for complete loose coupling.
    """

    def __init__(
        self,
        broker_client: BaseBrokerClient,
        cache: BaseCache,
        session_maker: sessionmaker
    ):
        self.broker = broker_client
        self.cache = cache
        self.session_maker = session_maker
        self.is_running = False

    async def start(self) -> None:
        """
        Loads static database metadata, boots cache, connects broker, and subscribes.
        """
        if self.is_running:
            return

        logger.info("Starting Market Data Service...")
        self.is_running = True

        # 1. Fetch static F&O contracts from DB
        db = self.session_maker()
        try:
            # Select active companies with their lot size.
            # GROUP BY ensures one row per symbol even with multiple expiry months
            # (lot sizes are identical across expiries for the same underlying).
            records = db.query(
                Company.symbol,
                Company.name,
                func.min(LotSize.lot_size).label("lot_size")
            ).join(
                LotSize, Company.symbol == LotSize.symbol
            ).filter(
                Company.is_active == True
            ).group_by(
                Company.symbol, Company.name
            ).order_by(Company.symbol).all()
            
            if not records:
                logger.warning(
                    "No active F&O symbols found in PostgreSQL. "
                    "Seeding static metadata is required."
                )
            
            # 2. Seed Cache Layer
            await self.cache.initialize(records)
            
            # 3. Register unified callback with Broker Layer
            self.broker.register_tick_callback(self._on_tick)
            
            # 4. Connect to broker WebSocket
            await self.broker.connect()
            
            # 5. Subscribe to instruments
            symbols = [r.symbol for r in records]
            if symbols:
                logger.info(f"Subscribing broker to {len(symbols)} F&O symbols...")
                await self.broker.subscribe(symbols)
                
        except Exception as e:
            logger.error(f"Failed to start Market Data Service: {str(e)}", exc_info=True)
            self.is_running = False
            raise e
        finally:
            db.close()

    async def stop(self) -> None:
        """
        Gracefully stops stream ingestion.
        """
        if not self.is_running:
            return
            
        logger.info("Stopping Market Data Service...")
        self.is_running = False
        await self.broker.disconnect()
        logger.info("Market Data Service stopped.")

    async def _on_tick(
        self, 
        symbol: str, 
        spot: float, 
        current_bid: float, 
        current_ask: float, 
        next_bid: float, 
        next_ask: float, 
        far_bid: float, 
        far_ask: float
    ) -> None:
        """
        Tick callback triggered from the Broker Client.
        Sends prices directly to the Cache layer.
        """
        if not self.is_running:
            return
        await self.cache.update_prices(
            symbol, 
            spot, 
            current_bid, 
            current_ask, 
            next_bid, 
            next_ask, 
            far_bid, 
            far_ask
        )
