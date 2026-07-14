import os
import io
import re
import zipfile
import urllib.request
import csv
from datetime import datetime
from typing import List, Dict, Tuple
from sqlalchemy.orm import Session
from app.db.models import Company, LotSize
from app.utils.logger import setup_logger
from app.utils.retry import retry_sync

logger = setup_logger("shoonya_sync_service")

# NSE test symbols: e.g. "011NSETEST", "181NSETEST"
_TEST_SYMBOL_RE = re.compile(r"^\d+NSETEST$", re.IGNORECASE)


def _is_test_symbol(symbol: str) -> bool:
    """Return True if the symbol matches a known NSE test-instrument pattern."""
    return bool(_TEST_SYMBOL_RE.match(symbol))

class ShoonyaSyncService:
    """
    Zero-Cost Service that pulls active F&O listings directly from the 
    Finvasia Shoonya Daily Instrument Master and updates the local PostgreSQL database.
    """

    NFO_URL = "https://api.shoonya.com/NFO_symbols.txt.zip"
    NSE_URL = "https://api.shoonya.com/NSE_symbols.txt.zip"

    @classmethod
    @retry_sync(exceptions=Exception, tries=3, delay=5.0)
    def sync_master_data(cls, db: Session) -> Tuple[int, int]:
        """
        Main synchronization function. 
        Downloads both NFO (Futures) and NSE (Spot) master files, 
        processes the current, next, and far-month expiries, and upserts them to the database.
        """
        logger.info("Downloading daily Shoonya F&O instrument masters...")
        nfo_contracts = cls._download_and_parse_zip(cls.NFO_URL)
        nse_instruments = cls._download_and_parse_zip(cls.NSE_URL)
        
        logger.info(f"Downloaded {len(nfo_contracts)} derivative contracts and {len(nse_instruments)} cash instruments.")

        # 1. Filter for stock futures (FUTSTK)
        futures = [c for c in nfo_contracts if c.get("Instrument") == "FUTSTK"]
        if not futures:
            logger.error("No active stock futures contracts found in NFO master file.")
            return 0, 0

        # Group futures contracts by Underlying Symbol (e.g. RELIANCE)
        underlyings: Dict[str, List[dict]] = {}
        for fut in futures:
            sym = fut.get("Symbol")
            if sym:
                underlyings.setdefault(sym, []).append(fut)

        # 2. Map cash equity tokens for Spot price feeds
        # Map Symbol -> Token for NSE Equity
        equity_map = {}
        for inst in nse_instruments:
            # Filter for EQ (standard equity) and INDEX instruments
            if inst.get("Instrument") in ("EQ", "INDEX"):
                sym = inst.get("Symbol")
                tok = inst.get("Token")
                if sym and tok:
                    equity_map[sym] = tok

        # Map indices spot feeds (NIFTY 50 -> NSE Index token)
        # Typically Index spots are available under special codes (e.g. NSE|26000 for Nifty 50)
        equity_map["NIFTY"] = "26000"
        equity_map["BANKNIFTY"] = "26009"
        equity_map["FINNIFTY"] = "26017"

        # 3. Synchronize with local DB
        company_count = 0
        lot_size_count = 0

        try:
            # Mark all existing companies as inactive initially
            db.query(Company).update({Company.is_active: False})
            db.flush()

            for sym, contracts in underlyings.items():
                # Skip NSE test instruments (e.g. "011NSETEST")
                if _is_test_symbol(sym):
                    continue

                # Sort contracts by Expiry date to find the 3 closest expiries
                # Expiry format in Shoonya files is typically DD-MMM-YYYY or YYYY-MM-DD
                # We will parse it dynamically
                valid_contracts = []
                for c in contracts:
                    exp_str = c.get("Expiry")
                    if not exp_str:
                        continue
                    try:
                        # Common formats: '26-NOV-2026' or '2026-11-26'
                        if "-" in exp_str:
                            parts = exp_str.split("-")
                            if len(parts[1]) == 3: # MMM (e.g. NOV)
                                exp_dt = datetime.strptime(exp_str, "%d-%b-%Y")
                            else:
                                exp_dt = datetime.strptime(exp_str, "%Y-%m-%d")
                        else:
                            exp_dt = datetime.strptime(exp_str, "%d%b%Y")
                        
                        valid_contracts.append((exp_dt, c))
                    except Exception:
                        continue

                if not valid_contracts:
                    continue

                # Sort by chronological date
                valid_contracts.sort(key=lambda x: x[0])
                
                # Take the top 3 closest expiries (Near, Next, Far months)
                top_3 = valid_contracts[:3]
                
                # Check if we have spot token for this underlying
                spot_token = equity_map.get(sym)
                if not spot_token:
                    # Skip if we can't link the spot price feed
                    continue

                # Create/Update Company record
                company = db.query(Company).filter(Company.symbol == sym).first()
                company_name = top_3[0][1].get("Symbol") + " India" # fallback name
                
                if not company:
                    company = Company(
                        symbol=sym,
                        name=company_name,
                        exchange="NSE",
                        is_active=True,
                        spot_token=spot_token
                    )
                    db.add(company)
                else:
                    company.is_active = True
                    company.spot_token = spot_token
                
                db.flush()
                company_count += 1

                # Clean up existing old lot sizes/expiry contracts for this symbol
                db.query(LotSize).filter(LotSize.symbol == sym).delete()
                
                # Insert the 3 new contract rows
                for exp_dt, contract_data in top_3:
                    expiry_month_str = exp_dt.strftime("%Y-%m") # '2026-07'
                    lot_size = int(contract_data.get("LotSize", 0))
                    token = contract_data.get("Token")

                    lot_record = LotSize(
                        symbol=sym,
                        lot_size=lot_size,
                        expiry_month=expiry_month_str,
                        token=token
                    )
                    db.add(lot_record)
                    lot_size_count += 1

            # Ensure INDIAVIX exists as a Company and has a dummy LotSize
            vix_company = db.query(Company).filter(Company.symbol == "INDIAVIX").first()
            if not vix_company:
                vix_company = Company(
                    symbol="INDIAVIX",
                    name="India Volatility Index",
                    exchange="NSE",
                    is_active=True,
                    spot_token="26017"
                )
                db.add(vix_company)
            else:
                vix_company.is_active = True
                vix_company.spot_token = "26017"
            db.flush()

            vix_lot = db.query(LotSize).filter(LotSize.symbol == "INDIAVIX").first()
            if not vix_lot:
                vix_lot = LotSize(
                    symbol="INDIAVIX",
                    lot_size=1,
                    expiry_month="current",
                    token="26017"
                )
                db.add(vix_lot)

            db.commit()
            logger.info(f"Successfully synced: {company_count} Companies, {lot_size_count} Expiry Contracts (including INDIAVIX).")
            return company_count, lot_size_count

        except Exception as e:
            db.rollback()
            logger.error(f"Failed to write Shoonya sync database update: {e}", exc_info=True)
            raise e

    @classmethod
    def _download_and_parse_zip(cls, url: str) -> List[Dict[str, str]]:
        """
        Helper method to download a ZIP file from Shoonya website,
        extract the text file, and parse it as a CSV directory listing.
        """
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        req = urllib.request.Request(url, headers=headers)
        
        try:
            with urllib.request.urlopen(req) as response:
                zip_data = response.read()
                
            with zipfile.ZipFile(io.BytesIO(zip_data)) as z:
                # Find the single .txt file in the zip
                filename = [name for name in z.namelist() if name.endswith(".txt")][0]
                with z.open(filename) as f:
                    # Shoonya symbols are comma-separated text files
                    text_content = f.read().decode('utf-8')
                    
            # Parse CSV
            reader = csv.DictReader(io.StringIO(text_content))
            return [row for row in reader]
            
        except Exception as e:
            logger.error(f"Failed downloading and parsing instrument zip from {url}: {e}")
            raise e

async def daily_sync_scheduler():
    """
    Background loop that runs daily to sync Shoonya Master data.
    Runs every morning at 8:15 AM (local time).
    """
    import asyncio
    from datetime import datetime, time, timedelta
    from app.db.session import SessionLocal

    logger.info("Daily Shoonya Sync Scheduler started.")

    while True:
        try:
            now = datetime.now()
            target_time = datetime.combine(now.date(), time(8, 15, 0))
            if now >= target_time:
                target_time += timedelta(days=1)

            sleep_seconds = (target_time - now).total_seconds()
            logger.info(f"Next Shoonya instrument master sync scheduled at {target_time} (in {sleep_seconds:.1f} seconds)")

            await asyncio.sleep(sleep_seconds)

            logger.info("Triggering scheduled Shoonya instrument master sync...")
            db = SessionLocal()
            try:
                # Run the sync in a separate thread so it doesn't block the async loop
                loop = asyncio.get_running_loop()
                company_count, lot_size_count = await loop.run_in_executor(
                    None, ShoonyaSyncService.sync_master_data, db
                )
                logger.info(f"Scheduled Shoonya sync completed: {company_count} companies, {lot_size_count} lot sizes updated.")
            except Exception as e:
                logger.error(f"Error during scheduled Shoonya sync: {e}", exc_info=True)
            finally:
                db.close()

        except asyncio.CancelledError:
            logger.info("Daily Shoonya Sync Scheduler cancelled.")
            break
        except Exception as e:
            logger.error(f"Error in Daily Shoonya Sync Scheduler: {e}", exc_info=True)
            await asyncio.sleep(60.0)  # Wait a minute before retrying scheduler loop on unexpected error

