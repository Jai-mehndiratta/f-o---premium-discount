import csv
import json
from pathlib import Path
from sqlalchemy.orm import Session
from app.db.models import Company, LotSize
from app.utils.logger import setup_logger
from app.utils.retry import retry_sync

logger = setup_logger("lot_size_service")

class LotSizeService:
    """
    Business Logic Layer Service.
    Loads and updates F&O companies and static contract lot sizes into PostgreSQL from local files.
    """
    
    @staticmethod
    @retry_sync(exceptions=Exception, tries=3, delay=1.0)
    def sync_from_csv(file_path: str, db: Session) -> int:
        """
        Synchronously parses and updates company metadata from a local CSV file.
        Uses backoff retries for database connection safety.
        CSV columns expected: SYMBOL, COMPANY_NAME, LOT_SIZE, EXPIRY_MONTH
        """
        path = Path(file_path)
        if not path.exists():
            logger.error(f"Contract file not found: {file_path}")
            return 0

        count = 0
        try:
            with open(path, mode="r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                
                for row in reader:
                    symbol = row.get("SYMBOL", "").strip().upper()
                    name = row.get("COMPANY_NAME", "").strip() or f"{symbol} India"
                    lot_size_str = row.get("LOT_SIZE", "0").strip()
                    expiry_month = row.get("EXPIRY_MONTH", "").strip() or "2026-07"
                    
                    if not symbol or not lot_size_str:
                        continue
                    
                    try:
                        lot_size = int(float(lot_size_str))
                    except ValueError:
                        continue
                    
                    # 1. Upsert Company record
                    company = db.query(Company).filter(Company.symbol == symbol).first()
                    if not company:
                        company = Company(
                            symbol=symbol, 
                            name=name, 
                            exchange="NSE", 
                            is_active=True
                        )
                        db.add(company)
                        db.flush()  # flush to populate symbols to enforce Foreign Keys
                    else:
                        if company.name != name:
                            company.name = name
                    
                    # 2. Upsert LotSize record
                    lot_record = db.query(LotSize).filter(
                        LotSize.symbol == symbol,
                        LotSize.expiry_month == expiry_month
                    ).first()
                    
                    if not lot_record:
                        lot_record = LotSize(
                            symbol=symbol,
                            lot_size=lot_size,
                            expiry_month=expiry_month
                        )
                        db.add(lot_record)
                    else:
                        lot_record.lot_size = lot_size
                        
                    count += 1
                
                db.commit()
                logger.info(f"LotSizeService: Synced {count} contract records from CSV.")
                
        except Exception as e:
            db.rollback()
            logger.error(f"LotSizeService failed to sync CSV data: {str(e)}", exc_info=True)
            raise e

        return count

    @staticmethod
    @retry_sync(exceptions=Exception, tries=3, delay=1.0)
    def sync_from_json(file_path: str, db: Session) -> int:
        """
        Synchronously parses and updates company metadata from a local JSON file.
        JSON format:
        [
          {"symbol": "RELIANCE", "company_name": "RELIANCE LTD", "lot_size": 250, "expiry_month": "2026-07"},
          ...
        ]
        """
        path = Path(file_path)
        if not path.exists():
            logger.error(f"Contract file not found: {file_path}")
            return 0

        count = 0
        try:
            with open(path, mode="r", encoding="utf-8") as f:
                data = json.load(f)
                
                for item in data:
                    symbol = item.get("symbol", "").strip().upper()
                    name = item.get("company_name", "").strip() or f"{symbol} India"
                    lot_size = int(item.get("lot_size", 0))
                    expiry_month = item.get("expiry_month", "").strip() or "2026-07"
                    
                    if not symbol or lot_size <= 0:
                        continue
                    
                    # 1. Upsert Company
                    company = db.query(Company).filter(Company.symbol == symbol).first()
                    if not company:
                        company = Company(
                            symbol=symbol, 
                            name=name, 
                            exchange="NSE", 
                            is_active=True
                        )
                        db.add(company)
                        db.flush()
                    else:
                        if company.name != name:
                            company.name = name
                    
                    # 2. Upsert LotSize
                    lot_record = db.query(LotSize).filter(
                        LotSize.symbol == symbol,
                        LotSize.expiry_month == expiry_month
                    ).first()
                    
                    if not lot_record:
                        lot_record = LotSize(
                            symbol=symbol,
                            lot_size=lot_size,
                            expiry_month=expiry_month
                        )
                        db.add(lot_record)
                    else:
                        lot_record.lot_size = lot_size
                        
                    count += 1
                    
                db.commit()
                logger.info(f"LotSizeService: Synced {count} contract records from JSON.")
                
        except Exception as e:
            db.rollback()
            logger.error(f"LotSizeService failed to sync JSON data: {str(e)}", exc_info=True)
            raise e

        return count
