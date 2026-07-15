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
    Initializes PostgreSQL tables, seeds F&O metadata from CSV if needed,
    and starts the background services (Angel One only).
    """
    import asyncio

    # NOTE: Shoonya sync is DISABLED — we use Angel One as the active broker.
    # The ShoonyaSyncService module is preserved in services/shoonya_sync.py
    # for future use only. Do not import or activate it here.

    logger.info("Initializing F&O Analytics Dashboard backend (Angel One broker)...")

    # 1. Create database schema synchronously
    try:
        Base.metadata.create_all(bind=sync_engine)
        logger.info("PostgreSQL database tables created/verified successfully.")

        # Ensure vix_value column exists on daily_premiums (idempotent migration)
        with sync_engine.connect() as conn:
            from sqlalchemy import text
            conn.execute(text("ALTER TABLE daily_premiums ADD COLUMN IF NOT EXISTS vix_value DOUBLE PRECISION;"))
            conn.commit()
    except Exception as e:
        logger.critical(f"Failed to create database schema: {e}", exc_info=True)
        raise e

    # 2. Seed F&O metadata from CSV if the DB is empty
    db = SessionLocal()
    try:
        # Angel One uses its live scrip master at runtime — no daily DB sync required.
        # CSV seeding is only a bootstrap fallback when the DB has no companies.
        existing_company_count = db.query(Company).filter(Company.is_active == True).count()
        if existing_company_count == 0:
            logger.info(f"DB empty — seeding F&O metadata from CSV: {settings.LOT_SIZE_FILE_PATH}")
            LotSizeService.sync_from_csv(settings.LOT_SIZE_FILE_PATH, db)
        else:
            logger.info(
                f"DB already has {existing_company_count} active companies — "
                f"skipping CSV seed. Angel One scrip master resolves tokens at runtime."
            )

    except Exception as e:
        logger.error(f"Failed to run startup seeding: {e}", exc_info=True)
    finally:
        db.close()

    # 3. Start Angel One daily re-auth scheduler
    # NOTE: Angel One JWT tokens expire at midnight — the scheduler re-authenticates
    #       at 8:15 AM every day to keep the feed alive.
    # NOTE: Shoonya daily sync scheduler is DISABLED (future use only).
    reauth_task = None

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

    # 6. Start daily premium snapshot scheduler (saves at 3:35 PM IST)
    from app.api.dependencies import get_cache
    snapshot_task = asyncio.create_task(
        _daily_premium_snapshot(get_cache())
    )

    logger.info("Dashboard API is online and accepting connections.")

    yield

    logger.info("Shutting down F&O Analytics Dashboard backend...")
    # Stop Angel One re-auth task
    if reauth_task:
        logger.info("Stopping Angel One re-auth task...")
        reauth_task.cancel()
        try:
            await reauth_task
        except asyncio.CancelledError:
            pass
    # Stop daily snapshot task
    if snapshot_task:
        snapshot_task.cancel()
        try:
            await snapshot_task
        except asyncio.CancelledError:
            pass
    await market_data_service.stop()
    await ws_manager.stop()
    logger.info("Server shutdown complete.")


async def _daily_premium_snapshot(cache) -> None:
    """
    Background task that saves today's weighted avg premium and VIX
    to the DailyPremium table at 3:35 PM IST every day (Mon-Fri).
    This powers the historical comparison on the dashboard.
    """
    import asyncio as aio
    from datetime import datetime, time, timedelta

    logger.info("Daily premium snapshot scheduler started (fires at 15:35 IST).")

    while True:
        try:
            now = datetime.now()
            target = datetime.combine(now.date(), time(15, 35, 0))
            if now >= target:
                target += timedelta(days=1)

            sleep_s = (target - now).total_seconds()
            logger.info(f"Next daily premium snapshot at {target} (in {sleep_s:.0f}s)")
            await aio.sleep(sleep_s)

            # Skip weekends (Saturday=5, Sunday=6)
            today = datetime.now()
            if today.weekday() >= 5:
                logger.info("Weekend — skipping daily premium snapshot.")
                continue

            # Fetch current snapshot from cache
            snapshot = await cache.get_snapshot()
            if not snapshot:
                logger.warning("Daily snapshot: cache is empty, skipping.")
                continue

            # Calculate weighted avg premium (same formula as frontend)
            sum_weighted_pct = 0.0
            sum_weight = 0.0
            vix = 0.0
            count = 0

            for symbol, item in snapshot.items():
                if symbol == "INDIAVIX":
                    vix = item.get("cmp", 0.0)
                    continue
                cur_bid = item.get("current_bid_percent", 0.0)
                cur_ask = item.get("current_ask_percent", 0.0)
                cur_pct = (cur_bid + cur_ask) / 2.0
                cmp = item.get("cmp", 0.0)
                lot = item.get("lot_size", 0)
                if cur_pct != 0.0 and cmp > 0 and lot > 0:
                    weight = cmp * lot
                    sum_weighted_pct += cur_pct * weight
                    sum_weight += weight
                    count += 1

            avg_premium = (sum_weighted_pct / sum_weight) if sum_weight > 0 else 0.0
            date_str = today.strftime("%Y-%m-%d")

            # Save to DB
            db = SessionLocal()
            try:
                from app.db.models import DailyPremium
                existing = db.query(DailyPremium).filter(DailyPremium.date == date_str).first()
                if existing:
                    existing.premium_percent = round(avg_premium, 6)
                    existing.vix_value = round(vix, 2) if vix > 0 else None
                else:
                    db.add(DailyPremium(
                        date=date_str,
                        premium_percent=round(avg_premium, 6),
                        vix_value=round(vix, 2) if vix > 0 else None,
                    ))
                db.commit()
                logger.info(
                    f"Daily premium snapshot saved: date={date_str} "
                    f"avg_premium={avg_premium:.4f}% vix={vix:.2f} "
                    f"underlyings={count}"
                )
            except Exception as e:
                logger.error(f"Failed to save daily premium snapshot: {e}", exc_info=True)
                db.rollback()
            finally:
                db.close()

        except aio.CancelledError:
            logger.info("Daily premium snapshot scheduler cancelled.")
            break
        except Exception as e:
            logger.error(f"Daily snapshot scheduler error: {e}", exc_info=True)
            await aio.sleep(60.0)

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
