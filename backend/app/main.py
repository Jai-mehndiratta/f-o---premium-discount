import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.db.session import sync_engine, Base, SessionLocal
from app.db.models import Company
from app.services.lot_size import LotSizeService
from app.api.dependencies import get_market_data_service
from app.api.routes import static, websocket
from app.api.routes.websocket import ws_manager
from app.utils.logger import setup_logger

logger = setup_logger("app_main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI Lifespan management.
    Initializes PostgreSQL tables, seeds or syncs instrument metadata,
    and starts the background services.
    """
    import asyncio
    from app.services.shoonya_sync import ShoonyaSyncService, daily_sync_scheduler
    
    logger.info("Initializing F&O Analytics Dashboard backend...")
    
    # 1. Create database schema synchronously
    try:
        Base.metadata.create_all(bind=sync_engine)
        logger.info("PostgreSQL database tables created/verified successfully.")
    except Exception as e:
        logger.critical(f"Failed to create database schema: {e}", exc_info=True)
        raise e

    # 2. Seed/Sync metadata — always try Shoonya public master first (no auth required)
    db = SessionLocal()
    try:
        logger.info("Syncing live F&O instrument master data from Shoonya public API...")
        try:
            company_count, lot_size_count = ShoonyaSyncService.sync_master_data(db)
            logger.info(f"Live Shoonya sync completed. {company_count} companies and {lot_size_count} contracts loaded.")
        except Exception as e:
            logger.error(f"Failed to sync Shoonya master data on startup: {e}.", exc_info=True)
            company_count = db.query(Company).count()
            if company_count == 0:
                logger.info(f"Database empty — falling back to CSV seeding from: {settings.LOT_SIZE_FILE_PATH}")
                LotSizeService.sync_from_csv(settings.LOT_SIZE_FILE_PATH, db)
            else:
                logger.info(f"Database contains {company_count} existing records; skipping CSV fallback.")
    except Exception as e:
        logger.error(f"Failed to run contract seeding/sync on startup: {e}")
    finally:
        db.close()

    # 3. Start broker-specific daily schedulers
    broker_type = settings.BROKER_CLIENT_TYPE.lower().strip()
    sync_task = None
    reauth_task = None

    if broker_type == "shoonya":
        sync_task = asyncio.create_task(daily_sync_scheduler())
    elif broker_type == "angel_one":
        from app.broker.angel_one import angel_one_daily_reauth
        from app.api.dependencies import get_broker
        reauth_task = asyncio.create_task(
            angel_one_daily_reauth(get_broker())
        )

    # 4. Start Presentation Layer WebSocket Manager
    await ws_manager.start()

    # 5. Start Market Data Layer Coordinator via Dependency Injection
    market_data_service = get_market_data_service()
    await market_data_service.start()

    logger.info("Dashboard API is online and accepting connections.")

    yield

    logger.info("Shutting down F&O Analytics Dashboard backend...")
    # Stop services in reverse sequence
    for task, name in [(sync_task, "Shoonya sync"), (reauth_task, "Angel One re-auth")]:
        if task:
            logger.info(f"Stopping {name} task...")
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    await market_data_service.stop()
    await ws_manager.stop()
    logger.info("Server shutdown complete.")

app = FastAPI(
    title=settings.APP_NAME,
    description="Production-grade F&O Premium/Discount Analytics Dashboard Backend",
    version="1.0.0",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Route registration
app.include_router(static.router)
app.include_router(websocket.router)

@app.get("/health")
async def health_check():
    """Service health verification endpoint."""
    return {"status": "ok", "app": settings.APP_NAME}
