import logging
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from app.db.session import get_db_session, SessionLocal
from app.db.models import Company, LotSize
from app.api.schemas import CompanyMetadata
from app.config import settings
from app.services.lot_size import LotSizeService
from app.utils.logger import setup_logger

logger = setup_logger("api_routes_static")
router = APIRouter(prefix="/api")

@router.get("/bootstrap", response_model=List[CompanyMetadata])
async def get_bootstrap_data(db: AsyncSession = Depends(get_db_session)):
    """
    Bootstrap endpoint that returns F&O static metadata (symbol, company name, lot size)
    to instantly draw the client table layout on initial page load.
    Runs asynchronously on PostgreSQL.
    """
    try:
        query = select(
            Company.symbol,
            Company.name,
            LotSize.lot_size
        ).join(
            LotSize, Company.symbol == LotSize.symbol
        ).filter(
            Company.is_active == True
        ).distinct(Company.symbol)
        
        result = await db.execute(query)
        records = result.all()
        
        return [
            CompanyMetadata(symbol=r.symbol, name=r.name, lot_size=r.lot_size)
            for r in records
        ]
    except Exception as e:
        logger.error(f"Failed to fetch bootstrap data: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal Server Error")

@router.post("/sync-lot-sizes")
async def trigger_sync_lot_sizes(background_tasks: BackgroundTasks):
    """
    Asynchronously triggers the parsing of the local contract CSV
    and imports/syncs metadata to PostgreSQL.
    """
    def sync_task():
        db = SessionLocal()
        try:
            LotSizeService.sync_from_csv(settings.LOT_SIZE_FILE_PATH, db)
        except Exception as e:
            logger.error(f"Asynchronous metadata CSV sync failed: {e}")
        finally:
            db.close()
            
    background_tasks.add_task(sync_task)
    return {"status": "success", "message": "F&O lot size sync started in the background."}
