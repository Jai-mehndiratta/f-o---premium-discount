from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from app.config import settings
from app.utils.logger import setup_logger

logger = setup_logger("db_session")

# Clean connection string for asyncpg (remove incompatible parameters like sslmode)
db_url = settings.DATABASE_URL
connect_args = {}

# If database connection is on a cloud platform (like Neon or AWS), enable SSL via connect_args
if "neon.tech" in db_url or "amazonaws.com" in db_url or "ssl" in db_url or "sslmode" in db_url:
    connect_args["ssl"] = True
    
# Strip query parameters (like ?sslmode=require) from asyncpg URL
if "?" in db_url:
    db_url = db_url.split("?")[0]

logger.info("Initializing async PostgreSQL engine...")
async_engine = create_async_engine(
    db_url,
    echo=False,
    future=True,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    connect_args=connect_args
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)

# PostgreSQL Sync Engine (CLI Tools/Migrations/Lot Size Seeding)
logger.info("Initializing sync PostgreSQL engine...")
# Be explicit about the DBAPI. A bare `postgresql://` URL can select a
# different default driver depending on the SQLAlchemy release, which breaks
# startup when that driver isn't installed.
sync_url = settings.SYNC_DATABASE_URL
if sync_url.startswith("postgresql://"):
    sync_url = "postgresql+psycopg2://" + sync_url[len("postgresql://"):]
elif sync_url.startswith("postgres://"):
    sync_url = "postgresql+psycopg2://" + sync_url[len("postgres://"):]

sync_engine = create_engine(
    sync_url,
    echo=False,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(
    bind=sync_engine,
    autocommit=False,
    autoflush=False,
)

Base = declarative_base()

async def get_db_session() -> AsyncSession:
    """
    FastAPI dependency that yields an active database session
    and rolls back on exceptions.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception as e:
            logger.error(f"Database session encountered exception: {str(e)}", exc_info=True)
            await session.rollback()
            raise
        finally:
            await session.close()
