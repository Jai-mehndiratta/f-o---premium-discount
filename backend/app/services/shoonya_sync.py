# =============================================================================
# SHOONYA (FINVASIA) DAILY INSTRUMENT MASTER SYNC SERVICE
# =============================================================================
# NOTE: This entire module is DISABLED for now.
#       We are currently using Angel One as our live broker.
#       Shoonya sync downloads the NFO/NSE instrument master from Finvasia's
#       public API and seeds our PostgreSQL database.
#       This is preserved here for FUTURE USE only — when/if Shoonya
#       credentials and API access are provisioned, re-enable this module.
# =============================================================================

# import os
# import io
# import re
# import zipfile
# import urllib.request
# import csv
# from datetime import datetime
# from typing import List, Dict, Tuple
# from sqlalchemy.orm import Session
# from app.db.models import Company, LotSize
# from app.utils.logger import setup_logger
# from app.utils.retry import retry_sync
#
# logger = setup_logger("shoonya_sync_service")
#
# # NSE test symbols: e.g. "011NSETEST", "181NSETEST"
# _TEST_SYMBOL_RE = re.compile(r"^\d+NSETEST$", re.IGNORECASE)
#
#
# def _is_test_symbol(symbol: str) -> bool:
#     """Return True if the symbol matches a known NSE test-instrument pattern."""
#     return bool(_TEST_SYMBOL_RE.match(symbol))
#
#
# class ShoonyaSyncService:
#     """
#     Zero-Cost Service that pulls active F&O listings directly from the
#     Finvasia Shoonya Daily Instrument Master and updates the local PostgreSQL database.
#     """
#
#     NFO_URL = "https://api.shoonya.com/NFO_symbols.txt.zip"
#     NSE_URL = "https://api.shoonya.com/NSE_symbols.txt.zip"
#
#     @classmethod
#     @retry_sync(exceptions=Exception, tries=3, delay=5.0)
#     def sync_master_data(cls, db: Session) -> Tuple[int, int]:
#         """
#         Main synchronization function.
#         Downloads both NFO (Futures) and NSE (Spot) master files,
#         processes the current, next, and far-month expiries, and upserts them to the database.
#         """
#         logger.info("Downloading daily Shoonya F&O instrument masters...")
#         nfo_contracts = cls._download_and_parse_zip(cls.NFO_URL)
#         nse_instruments = cls._download_and_parse_zip(cls.NSE_URL)
#
#         logger.info(f"Downloaded {len(nfo_contracts)} derivative contracts and {len(nse_instruments)} cash instruments.")
#
#         futures = [c for c in nfo_contracts if c.get("Instrument") == "FUTSTK"]
#         if not futures:
#             logger.error("No active stock futures contracts found in NFO master file.")
#             return 0, 0
#
#         underlyings: Dict[str, List[dict]] = {}
#         for fut in futures:
#             sym = fut.get("Symbol")
#             if sym:
#                 underlyings.setdefault(sym, []).append(fut)
#
#         equity_map = {}
#         for inst in nse_instruments:
#             if inst.get("Instrument") in ("EQ", "INDEX"):
#                 sym = inst.get("Symbol")
#                 tok = inst.get("Token")
#                 if sym and tok:
#                     equity_map[sym] = tok
#
#         equity_map["NIFTY"] = "26000"
#         equity_map["BANKNIFTY"] = "26009"
#         equity_map["FINNIFTY"] = "26017"
#
#         company_count = 0
#         lot_size_count = 0
#
#         try:
#             db.query(Company).update({Company.is_active: False})
#             db.flush()
#
#             for sym, contracts in underlyings.items():
#                 if _is_test_symbol(sym):
#                     continue
#
#                 valid_contracts = []
#                 for c in contracts:
#                     exp_str = c.get("Expiry")
#                     if not exp_str:
#                         continue
#                     try:
#                         if "-" in exp_str:
#                             parts = exp_str.split("-")
#                             if len(parts[1]) == 3:
#                                 exp_dt = datetime.strptime(exp_str, "%d-%b-%Y")
#                             else:
#                                 exp_dt = datetime.strptime(exp_str, "%Y-%m-%d")
#                         else:
#                             exp_dt = datetime.strptime(exp_str, "%d%b%Y")
#                         valid_contracts.append((exp_dt, c))
#                     except Exception:
#                         continue
#
#                 if not valid_contracts:
#                     continue
#
#                 valid_contracts.sort(key=lambda x: x[0])
#                 top_3 = valid_contracts[:3]
#
#                 spot_token = equity_map.get(sym)
#                 if not spot_token:
#                     continue
#
#                 company = db.query(Company).filter(Company.symbol == sym).first()
#                 company_name = top_3[0][1].get("Symbol") + " India"
#
#                 if not company:
#                     company = Company(
#                         symbol=sym, name=company_name, exchange="NSE",
#                         is_active=True, spot_token=spot_token
#                     )
#                     db.add(company)
#                 else:
#                     company.is_active = True
#                     company.spot_token = spot_token
#
#                 db.flush()
#                 company_count += 1
#
#                 db.query(LotSize).filter(LotSize.symbol == sym).delete()
#
#                 for exp_dt, contract_data in top_3:
#                     expiry_month_str = exp_dt.strftime("%Y-%m")
#                     lot_size = int(contract_data.get("LotSize", 0))
#                     token = contract_data.get("Token")
#                     lot_record = LotSize(
#                         symbol=sym, lot_size=lot_size,
#                         expiry_month=expiry_month_str, token=token
#                     )
#                     db.add(lot_record)
#                     lot_size_count += 1
#
#             vix_company = db.query(Company).filter(Company.symbol == "INDIAVIX").first()
#             if not vix_company:
#                 vix_company = Company(
#                     symbol="INDIAVIX", name="India Volatility Index",
#                     exchange="NSE", is_active=True, spot_token="26017"
#                 )
#                 db.add(vix_company)
#             else:
#                 vix_company.is_active = True
#                 vix_company.spot_token = "26017"
#             db.flush()
#
#             vix_lot = db.query(LotSize).filter(LotSize.symbol == "INDIAVIX").first()
#             if not vix_lot:
#                 vix_lot = LotSize(
#                     symbol="INDIAVIX", lot_size=1,
#                     expiry_month="current", token="26017"
#                 )
#                 db.add(vix_lot)
#
#             db.commit()
#             logger.info(f"Successfully synced: {company_count} Companies, {lot_size_count} Expiry Contracts.")
#             return company_count, lot_size_count
#
#         except Exception as e:
#             db.rollback()
#             logger.error(f"Failed to write Shoonya sync database update: {e}", exc_info=True)
#             raise e
#
#     @classmethod
#     def _download_and_parse_zip(cls, url: str) -> List[Dict[str, str]]:
#         headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
#         req = urllib.request.Request(url, headers=headers)
#         try:
#             with urllib.request.urlopen(req) as response:
#                 zip_data = response.read()
#             with zipfile.ZipFile(io.BytesIO(zip_data)) as z:
#                 filename = [name for name in z.namelist() if name.endswith(".txt")][0]
#                 with z.open(filename) as f:
#                     text_content = f.read().decode('utf-8')
#             reader = csv.DictReader(io.StringIO(text_content))
#             return [row for row in reader]
#         except Exception as e:
#             logger.error(f"Failed downloading and parsing instrument zip from {url}: {e}")
#             raise e
#
#
# async def daily_sync_scheduler():
#     """
#     Background loop that runs daily to sync Shoonya Master data.
#     Runs every morning at 8:15 AM (local time).
#     """
#     import asyncio
#     from datetime import datetime, time, timedelta
#     from app.db.session import SessionLocal
#
#     logger.info("Daily Shoonya Sync Scheduler started.")
#
#     while True:
#         try:
#             now = datetime.now()
#             target_time = datetime.combine(now.date(), time(8, 15, 0))
#             if now >= target_time:
#                 target_time += timedelta(days=1)
#
#             sleep_seconds = (target_time - now).total_seconds()
#             logger.info(f"Next Shoonya sync at {target_time} (in {sleep_seconds:.1f}s)")
#
#             await asyncio.sleep(sleep_seconds)
#
#             logger.info("Triggering scheduled Shoonya instrument master sync...")
#             db = SessionLocal()
#             try:
#                 loop = asyncio.get_running_loop()
#                 company_count, lot_size_count = await loop.run_in_executor(
#                     None, ShoonyaSyncService.sync_master_data, db
#                 )
#                 logger.info(f"Scheduled Shoonya sync completed: {company_count} companies, {lot_size_count} lot sizes.")
#             except Exception as e:
#                 logger.error(f"Error during scheduled Shoonya sync: {e}", exc_info=True)
#             finally:
#                 db.close()
#
#         except asyncio.CancelledError:
#             logger.info("Daily Shoonya Sync Scheduler cancelled.")
#             break
#         except Exception as e:
#             logger.error(f"Error in Daily Shoonya Sync Scheduler: {e}", exc_info=True)
#             await asyncio.sleep(60.0)
