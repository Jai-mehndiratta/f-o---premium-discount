from fastapi import Depends
from app.config import settings
from app.cache.base import BaseCache
from app.cache.in_memory import InMemoryCache
from app.broker.base import BaseBrokerClient
from app.broker.dummy import DummyBrokerClient
from app.broker.simulated import SimulatedBrokerClient
from app.broker.kite import KiteBrokerClient
from app.broker.fyers import FyersBrokerClient
from app.services.market_data import MarketDataService
from app.db.session import SessionLocal

# Singleton instances (Shared across routes and background lifespan scopes)
_cache_instance = InMemoryCache()

# Dynamic Dependency Injection of the active Broker Client
_broker_instance = DummyBrokerClient()
broker_type = settings.BROKER_CLIENT_TYPE.lower().strip()

if broker_type == "simulated":
    _broker_instance = SimulatedBrokerClient()
elif broker_type == "kite":
    _broker_instance = KiteBrokerClient(
        api_key=settings.BROKER_API_KEY, 
        access_token=settings.BROKER_ACCESS_TOKEN
    )
elif broker_type == "fyers":
    _broker_instance = FyersBrokerClient(
        api_key=settings.BROKER_API_KEY, 
        access_token=settings.BROKER_ACCESS_TOKEN
    )
elif broker_type == "shoonya":
    from app.broker.shoonya import ShoonyaBrokerClient
    _broker_instance = ShoonyaBrokerClient(
        user_id=settings.SHOONYA_USER_ID,
        password=settings.SHOONYA_PASSWORD,
        api_key=settings.SHOONYA_API_KEY,
        totp_secret=settings.SHOONYA_TOTP_SECRET
    )
elif broker_type == "angel_one":
    from app.broker.angel_one import AngelOneBrokerClient
    _broker_instance = AngelOneBrokerClient(
        api_key=settings.ANGEL_API_KEY,
        client_id=settings.ANGEL_CLIENT_ID,
        mpin=settings.ANGEL_MPIN,
        totp_secret=settings.ANGEL_TOTP_SECRET,
    )

# Inject Cache, Broker, and SQLAlchemy Session Local into MarketDataService
_market_data_service_instance = MarketDataService(
    broker_client=_broker_instance,
    cache=_cache_instance,
    session_maker=SessionLocal
)

def get_cache() -> BaseCache:
    """Dependency provider for the Cache Layer interface."""
    return _cache_instance

def get_broker() -> BaseBrokerClient:
    """Dependency provider for the Broker integration interface."""
    return _broker_instance

def get_market_data_service() -> MarketDataService:
    """Dependency provider for the Market Data coordination layer."""
    return _market_data_service_instance
