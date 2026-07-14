import asyncio
import json
import logging
import threading
import time
from datetime import datetime
from typing import List, Optional, Dict

import pyotp
from SmartApi import SmartConnect
from SmartApi.smartWebSocketV2 import SmartWebSocketV2

from app.broker.base import BaseBrokerClient, TickCallback
from app.utils.logger import setup_logger

logger = setup_logger("angel_one_broker")


class AngelOneBrokerClient(BaseBrokerClient):
    """
    Live broker integration for Angel One SmartAPI (zero-cost API access).

    Auth flow:   API Key + Client ID + MPIN + TOTP → JWT + feed token
    Data flow:   WebSocket tick stream → aggregated spot + 3 futures → callback
    Tokens:      Resolved from Angel One's public scrip master JSON at runtime.
    """

    SCRIP_MASTER_URL = (
        "https://margincalculator.angelbroking.com/OpenAPI_File/files/"
        "OpenAPIScripMaster.json"
    )

    # Angel One exchange type codes
    EXCH_NSE = 1   # Cash equities (NSE_CM)
    EXCH_NFO = 2   # F&O (NSE_FO)

    def __init__(
        self,
        api_key: str,
        client_id: str,
        mpin: str,
        totp_secret: str,
    ) -> None:
        self.api_key = api_key
        self.client_id = client_id
        self.mpin = mpin
        self.totp_secret = totp_secret

        self.jwt_token: Optional[str] = None
        self.feed_token: Optional[str] = None

        self.tick_callback: Optional[TickCallback] = None
        self.subscribed_symbols: List[str] = []
        self.is_connected: bool = False

        # token_str → {symbol, type, exchange_type}
        self._token_map: Dict[str, Dict[str, str]] = {}
        # symbol → {spot, current, next, far}
        self._price_buffer: Dict[str, Dict[str, float]] = {}

        self._ws: Optional[SmartWebSocketV2] = None
        self._ws_thread: Optional[threading.Thread] = None
        self._listener_task: Optional[asyncio.Task] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None

        # Lazy-loaded scrip master cache
        self._scrip_master: Optional[List[dict]] = None
        self.smart_connect: Optional[SmartConnect] = None

    # ── BaseBrokerClient interface ──────────────────────────────────────

    def register_tick_callback(self, callback: TickCallback) -> None:
        self.tick_callback = callback

    async def connect(self) -> None:
        logger.info("Authenticating with Angel One SmartAPI...")
        self.loop = asyncio.get_running_loop()
        await self._authenticate()
        
        self.is_connected = True
        
        # Initialize SmartWebSocketV2
        self._ws = SmartWebSocketV2(
            auth_token=self.jwt_token,
            api_key=self.api_key,
            client_code=self.client_id,
            feed_token=self.feed_token
        )
        
        # Wire callbacks
        self._ws.on_data = self._on_ws_data
        self._ws.on_open = self._on_ws_open
        self._ws.on_close = self._on_ws_close
        self._ws.on_error = self._on_ws_error

        # Start the WebSocket client connection in a separate thread because it's blocking
        self._ws_thread = threading.Thread(target=self._ws.connect, daemon=True)
        self._ws_thread.start()
        
        logger.info("Angel One WebSocket connection established in background thread.")

    async def disconnect(self) -> None:
        self.is_connected = False
        if self._ws:
            try:
                self._ws.close_connection()
            except Exception as e:
                logger.warning(f"Error closing Angel One WS: {e}")
            self._ws = None
        if self._ws_thread:
            self._ws_thread = None
        logger.info("Angel One disconnected.")

    async def reconnect(self) -> None:
        """
        Full re-authentication cycle — used by the daily scheduler to refresh
        tokens that expire at midnight. Disconnects, re-logs in, reconnects,
        and re-subscribes to all previously subscribed symbols.
        """
        logger.info("Angel One daily token refresh: re-authenticating...")
        await self.disconnect()

        # Clear stale state
        self._token_map.clear()
        self._price_buffer.clear()
        self.jwt_token = None
        self.feed_token = None

        # Reconnect with fresh tokens (re-subscribes existing symbols)
        await self.connect()

        if self.subscribed_symbols:
            await asyncio.sleep(2.0)  # brief wait for WS handshake
            await self._subscribe_all_current()

        logger.info("Angel One daily token refresh complete.")

    async def subscribe(self, symbols: List[str]) -> None:
        new_symbols = []
        for symbol in symbols:
            if symbol not in self.subscribed_symbols:
                self.subscribed_symbols.append(symbol)
                new_symbols.append(symbol)

        if not self.is_connected or not self._ws:
            return

        tokens: List[dict] = []
        symbols_to_sub = new_symbols if new_symbols else symbols
        for symbol in symbols_to_sub:
            resolved = await self._resolve_angel_tokens(symbol)
            for token_str, meta in resolved.items():
                self._token_map[token_str] = meta
                tokens.append({
                    "exchangeType": meta["exchange_type"],
                    "token": token_str,
                })

        if tokens:
            merged: Dict[int, List[str]] = {}
            for t in tokens:
                ex = t["exchangeType"]
                merged.setdefault(ex, []).append(t["token"])

            token_list = [
                {"exchangeType": ex, "tokens": list(set(toks))}
                for ex, toks in merged.items()
            ]

            correlation_id = f"fo_dash_sub_{int(time.time())}"
            try:
                # Mode 1 is LTP (last traded price)
                self._ws.subscribe(correlation_id=correlation_id, mode=1, token_list=token_list)
                logger.info(
                    f"Angel One subscribed to {sum(len(m['tokens']) for m in token_list)} "
                    f"tokens across {len(token_list)} exchanges"
                )
            except Exception as e:
                logger.error(f"Failed to subscribe on Angel One WS: {e}")

    async def unsubscribe(self, symbols: List[str]) -> None:
        self.subscribed_symbols = [s for s in self.subscribed_symbols if s not in symbols]

        if not self.is_connected or not self._ws:
            return

        tokens_to_remove: Dict[int, List[str]] = {}
        for tok, meta in list(self._token_map.items()):
            if meta["symbol"] in symbols:
                ex = meta["exchange_type"]
                tokens_to_remove.setdefault(ex, []).append(tok)
                del self._token_map[tok]

        if tokens_to_remove:
            token_list = [
                {"exchangeType": ex, "tokens": list(set(toks))}
                for ex, toks in tokens_to_remove.items()
            ]
            correlation_id = f"fo_dash_unsub_{int(time.time())}"
            try:
                self._ws.unsubscribe(correlation_id=correlation_id, mode=1, token_list=token_list)
                logger.info(f"Angel One unsubscribed from tokens: {token_list}")
            except Exception as e:
                logger.error(f"Failed to unsubscribe on Angel One WS: {e}")

    async def _subscribe_all_current(self) -> None:
        """Helper to re-subscribe to all symbols in the current list."""
        if not self.subscribed_symbols:
            return
        logger.info(f"Re-subscribing to {len(self.subscribed_symbols)} symbols...")
        tokens: List[dict] = []
        for symbol in self.subscribed_symbols:
            resolved = await self._resolve_angel_tokens(symbol)
            for token_str, meta in resolved.items():
                self._token_map[token_str] = meta
                tokens.append({
                    "exchangeType": meta["exchange_type"],
                    "token": token_str,
                })

        if tokens:
            merged: Dict[int, List[str]] = {}
            for t in tokens:
                ex = t["exchangeType"]
                merged.setdefault(ex, []).append(t["token"])

            token_list = [
                {"exchangeType": ex, "tokens": list(set(toks))}
                for ex, toks in merged.items()
            ]

            correlation_id = f"fo_dash_resub_{int(time.time())}"
            try:
                self._ws.subscribe(correlation_id=correlation_id, mode=1, token_list=token_list)
            except Exception as e:
                logger.error(f"Failed to resubscribe on Angel One WS: {e}")

    # ── Authentication ──────────────────────────────────────────────────

    async def _authenticate(self) -> None:
        """Login via Angel One REST API using MPIN + TOTP."""
        totp = pyotp.TOTP(self.totp_secret.strip().replace(" ", "").upper()).now()
        
        self.smart_connect = SmartConnect(api_key=self.api_key)
        
        loop = asyncio.get_running_loop()
        try:
            session_data = await loop.run_in_executor(
                None,
                self.smart_connect.generateSession,
                self.client_id,
                self.mpin,
                totp
            )
            if not session_data.get("status"):
                raise ConnectionError(
                    f"Angel One login failed: {session_data.get('message', session_data)}"
                )
            self.jwt_token = session_data["data"]["jwtToken"]
            self.feed_token = session_data["data"].get("feedToken", self.jwt_token)
            logger.info("Angel One authentication successful.")
        except Exception as e:
            raise ConnectionError(f"Angel One auth error: {e}")

    # ── WebSocket callbacks ──────────────────────────────────────────────

    def _on_ws_open(self, wsapp):
        logger.info("Angel One WebSocket connection confirmed.")
        if self.subscribed_symbols and self.loop:
            asyncio.run_coroutine_threadsafe(
                self._subscribe_all_current(),
                self.loop
            )

    def _on_ws_close(self, wsapp):
        logger.warning("Angel One WebSocket connection closed.")

    def _on_ws_error(self, wsapp, error):
        logger.error(f"Angel One WebSocket error: {error}")

    def _on_ws_data(self, wsapp, data):
        """Bridge tick callback from background thread to asyncio event loop."""
        if not self.is_connected or not self.loop:
            return
        asyncio.run_coroutine_threadsafe(
            self._handle_raw_tick(data),
            self.loop
        )

    # ── Tick handling ───────────────────────────────────────────────────

    async def _handle_raw_tick(self, data: dict) -> None:
        """
        Parse Angel One tick and aggregate spot + 3 futures prices.
        Angel One sends prices in paise; we convert to rupees.
        """
        token = data.get("token")
        ltp_raw = data.get("last_traded_price")

        if not token or ltp_raw is None or ltp_raw <= 0 or token not in self._token_map:
            return

        # Angel One sends prices in paise (÷100 for rupees)
        ltp = float(ltp_raw) / 100.0
        mapping = self._token_map[token]
        symbol = mapping["symbol"]
        contract_type = mapping["type"]

        if symbol not in self._price_buffer:
            self._price_buffer[symbol] = {
                "spot": 0.0, "current": 0.0, "next": 0.0, "far": 0.0,
            }

        self._price_buffer[symbol][contract_type] = ltp

        prices = self._price_buffer[symbol]
        is_vix = symbol == "INDIAVIX"

        if is_vix:
            if prices["spot"] > 0.0 and self.tick_callback:
                try:
                    await self.tick_callback(
                        symbol,
                        prices["spot"],
                        0.0,
                        0.0,
                        0.0
                    )
                except Exception as e:
                    logger.error(f"Tick callback error for {symbol}: {e}")
        else:
            if all(prices.values()) and self.tick_callback:
                try:
                    await self.tick_callback(
                        symbol,
                        prices["spot"],
                        prices["current"],
                        prices["next"],
                        prices["far"],
                    )
                except Exception as e:
                    logger.error(f"Tick callback error for {symbol}: {e}")

    # ── Token resolution ────────────────────────────────────────────────

    async def _resolve_angel_tokens(self, symbol: str) -> Dict[str, dict]:
        """
        Map a symbol to its Angel One NSE spot + NFO futures tokens using
        the public scrip master JSON.
        Returns:  {token_str: {symbol, type, exchange_type}}
        """
        if self._scrip_master is None:
            await self._load_scrip_master()

        resolved: Dict[str, dict] = {}

        # 1. Resolve Spot Token
        # Direct lookup for indices to prevent confusion
        INDEX_SPOT_MAPPING = {
            "NIFTY": "26000",
            "BANKNIFTY": "26009",
            "FINNIFTY": "26037",
            "INDIAVIX": "26017"
        }

        if symbol in INDEX_SPOT_MAPPING:
            spot_token = INDEX_SPOT_MAPPING[symbol]
            resolved[spot_token] = {
                "symbol": symbol,
                "type": "spot",
                "exchange_type": self.EXCH_NSE,
            }
        else:
            # Look up standard equity cash token in scrip master
            for item in self._scrip_master or []:
                if (
                    item.get("symbol") == symbol
                    and item.get("exch_seg") == "NSE"
                    and item.get("instrumenttype") == ""
                ):
                    resolved[item["token"]] = {
                        "symbol": symbol,
                        "type": "spot",
                        "exchange_type": self.EXCH_NSE,
                    }
                    break

        # INDIAVIX has no futures, so stop here
        if symbol == "INDIAVIX":
            return resolved

        # 2. Find NFO futures tokens (current, next, far month)
        # Search for futures where 'name' matches the symbol (e.g. NIFTY, RELIANCE)
        # and segment is NFO, instrumenttype is FUTSTK or FUTIDX
        futures = [
            item
            for item in (self._scrip_master or [])
            if (
                item.get("name") == symbol
                and item.get("exch_seg") == "NFO"
                and item.get("instrumenttype") in ("FUTSTK", "FUTIDX")
            )
        ]

        # Parse and sort expiries chronologically
        def parse_expiry(exp_str: str) -> datetime:
            if not exp_str:
                return datetime.max
            for fmt in ("%d-%b-%Y", "%d%b%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(exp_str, fmt)
                except ValueError:
                    continue
            return datetime.max

        # Sort contracts by expiry date
        futures.sort(key=lambda x: parse_expiry(x.get("expiry", "")))
        
        type_labels = ["current", "next", "far"]
        for i, fut in enumerate(futures[:3]):
            resolved[fut["token"]] = {
                "symbol": symbol,
                "type": type_labels[i],
                "exchange_type": self.EXCH_NFO,
            }

        return resolved

    async def _load_scrip_master(self) -> None:
        """Download Angel One's public scrip master JSON (cached in memory)."""
        loop = asyncio.get_running_loop()
        logger.info("Downloading Angel One scrip master...")

        def _download():
            import urllib.request
            req = urllib.request.Request(
                self.SCRIP_MASTER_URL,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())

        try:
            self._scrip_master = await loop.run_in_executor(None, _download)
            logger.info(
                f"Angel One scrip master loaded: {len(self._scrip_master)} instruments."
            )
        except Exception as e:
            logger.error(f"Failed to download Angel One scrip master: {e}")
            self._scrip_master = []


# ── Daily re-auth scheduler (module-level) ──────────────────────────

async def angel_one_daily_reauth(broker: AngelOneBrokerClient):
    """
    Background loop that re-authenticates with Angel One daily at 8:15 AM,
    since Angel One tokens expire at midnight.
    """
    import asyncio as aio
    from datetime import datetime, time, timedelta

    logger.info("Angel One daily re-auth scheduler started.")

    while True:
        try:
            now = datetime.now()
            target = datetime.combine(now.date(), time(8, 15, 0))
            if now >= target:
                target += timedelta(days=1)

            sleep_s = (target - now).total_seconds()
            logger.info(
                f"Next Angel One re-auth at {target} (in {sleep_s:.0f}s)"
            )
            await aio.sleep(sleep_s)

            logger.info("Triggering daily Angel One token refresh...")
            await broker.reconnect()

        except aio.CancelledError:
            logger.info("Angel One daily re-auth scheduler cancelled.")
            break
        except Exception as e:
            logger.error(f"Angel One re-auth scheduler error: {e}", exc_info=True)
            await aio.sleep(60.0)
