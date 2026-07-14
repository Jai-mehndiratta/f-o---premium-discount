import asyncio
import json
import logging
import hashlib
import hmac
import base64
import time
import struct
from typing import List, Optional, Dict
import urllib.request
from app.broker.base import BaseBrokerClient, TickCallback
from app.utils.retry import retry_async

logger = logging.getLogger("shoonya_broker")

def generate_totp(secret: str) -> str:
    """
    Generates a standard 6-digit TOTP code using standard library Python.
    """
    if not secret:
        return "123456"
    secret = secret.strip().replace(" ", "")
    if secret.isdigit() and len(secret) == 6:
        return secret
    try:
        missing_padding = len(secret) % 8
        if missing_padding:
            secret += "=" * (8 - missing_padding)
        key = base64.b32decode(secret, casefold=True)
        counter = int(time.time() / 30)
        msg = struct.pack(">Q", counter)
        hs = hmac.new(key, msg, hashlib.sha1).digest()
        offset = hs[-1] & 0x0F
        code = (
            ((hs[offset] & 0x7F) << 24)
            | ((hs[offset + 1] & 0xFF) << 16)
            | ((hs[offset + 2] & 0xFF) << 8)
            | (hs[offset + 3] & 0xFF)
        )
        otp = code % 1_000_000
        return f"{otp:06d}"
    except Exception as e:
        logger.error(f"Error generating TOTP from secret: {e}")
        return "123456"

class ShoonyaBrokerClient(BaseBrokerClient):
    """
    Zero-Cost Real-Time Broker Integration using Finvasia Shoonya API (Noren API).
    Shoonya offers 100% free API access and zero brokerage.
    
    This implementation maps the connection, authentication, daily session setup,
    and websocket feeds for all Indian F&O segments.
    """

    def __init__(self, user_id: str, password: str, api_key: str, totp_secret: str):
        self.user_id = user_id
        self.password = password
        self.api_key = api_key
        self.totp_secret = totp_secret
        
        self.token: Optional[str] = None
        self.websocket_url = "wss://api.shoonya.com/NorenWSTap/"
        self.rest_url = "https://api.shoonya.com/NorenWSTap/"
        
        self.tick_callback: Optional[TickCallback] = None
        self.subscribed_symbols: List[str] = []
        self.is_connected = False
        
        # Token maps: token (str) -> symbol (str) -> type (spot, current, next, far)
        self.token_map: Dict[str, Dict[str, str]] = {}
        self._price_buffer: Dict[str, Dict[str, float]] = {}
        self._ws = None
        self._listener_task: Optional[asyncio.Task] = None

    def register_tick_callback(self, callback: TickCallback) -> None:
        self.tick_callback = callback

    async def connect(self) -> None:
        """
        Performs daily authentication using credentials + TOTP,
        and starts the WebSocket listener loop.
        """
        logger.info("Authenticating with Shoonya API (Zero-Cost)...")
        await self._authenticate()
        
        self.is_connected = True
        self._listener_task = asyncio.create_task(self._websocket_loop())
        logger.info("Shoonya API WebSocket connection established.")

    async def disconnect(self) -> None:
        self.is_connected = False
        if self._listener_task:
            self._listener_task.cancel()
        logger.info("Shoonya API disconnected.")

    async def subscribe(self, symbols: List[str]) -> None:
        """
        Subscribes to instruments for the given list of symbols.
        Maps the NSE spot token + 3 monthly futures contracts.
        """
        self.subscribed_symbols.extend(symbols)
        if not self.is_connected or not self._ws:
            return

        # Build Noren subscription string (e.g. NSE|26000#NFO|54623)
        tokens_to_subscribe = []
        for symbol in symbols:
            resolved = await self._resolve_shoonya_tokens(symbol)
            for token, meta in resolved.items():
                self.token_map[token] = meta
                exchange = meta["exchange"]
                tokens_to_subscribe.append(f"{exchange}|{token}")
                
        if tokens_to_subscribe:
            payload = {
                "t": "t", # Task Type: 't' for Touchline (Tick data)
                "k": "#".join(tokens_to_subscribe)
            }
            await self._ws.send(json.dumps(payload))
            logger.info(f"Shoonya subscribed to tokens: {tokens_to_subscribe}")

    async def unsubscribe(self, symbols: List[str]) -> None:
        if not self.is_connected or not self._ws:
            return
            
        tokens_to_unsubscribe = []
        for symbol in symbols:
            # Find all tokens belonging to this symbol in our map
            matching_tokens = [tok for tok, meta in self.token_map.items() if meta["symbol"] == symbol]
            for tok in matching_tokens:
                meta = self.token_map.pop(tok, None)
                if meta:
                    tokens_to_unsubscribe.append(f"{meta['exchange']}|{tok}")
                    
        if tokens_to_unsubscribe:
            payload = {
                "t": "u", # Unsubscribe
                "k": "#".join(tokens_to_unsubscribe)
            }
            await self._ws.send(json.dumps(payload))
            logger.info(f"Shoonya unsubscribed from tokens: {tokens_to_unsubscribe}")

    async def _authenticate(self) -> None:
        """
        Shoonya manual REST API login using password, API Key, and TOTP.
        Saves the daily session token.
        """
        # Calculate SHA256 of Password + API Key
        pwd_hash = hashlib.sha256(self.password.encode()).hexdigest()
        app_key = f"{self.user_id}{self.api_key}"
        app_key_hash = hashlib.sha256(app_key.encode()).hexdigest()
        
        totp = generate_totp(self.totp_secret)
        
        payload = {
            "apkversion": "1.0.0",
            "uid": self.user_id,
            "pwd": pwd_hash,
            "factor2": totp,
            "vc": f"{self.user_id}_API",
            "appkey": app_key_hash,
            "source": "API"
        }
        
        # Direct urllib post request to avoid external library dependencies
        req_data = ("jData=" + json.dumps(payload)).encode("utf-8")
        req = urllib.request.Request(f"{self.rest_url}QuickAuthenticate", data=req_data)
        
        try:
            with urllib.request.urlopen(req) as res:
                response = json.loads(res.read().decode())
                if response.get("stat") == "Ok":
                    self.token = response.get("susertoken")
                    logger.info("Shoonya authentication successful.")
                else:
                    raise ConnectionError(f"Shoonya auth failure: {response.get('emsg')}")
        except Exception as e:
            logger.error(f"Failed to authenticate with Shoonya: {e}")
            raise e

    async def _websocket_loop(self) -> None:
        """
        Async loop managing the raw Shoonya WebSocket stream.
        """
        import websockets
        
        while self.is_connected:
            try:
                async with websockets.connect(self.websocket_url) as ws:
                    self._ws = ws
                    
                    # Send authorization payload
                    auth_payload = {
                        "t": "c", # Connection
                        "uid": self.user_id,
                        "actkey": self.token,
                        "source": "API"
                    }
                    await ws.send(json.dumps(auth_payload))
                    
                    # Auto resubscribe if reconnecting
                    if self.subscribed_symbols:
                        await self.subscribe(self.subscribed_symbols)
                        
                    async for message in ws:
                        data = json.loads(message)
                        if data.get("t") == "tk": # Tick Touchline
                            await self._handle_raw_tick(data)
                            
            except (websockets.exceptions.ConnectionClosed, Exception) as e:
                logger.warning(f"Shoonya WS connection lost ({e}). Reconnecting in 5s...")
                await asyncio.sleep(5.0)
    async def _handle_raw_tick(self, data: dict) -> None:
        """
        Incoming tick handler that aggregates Spot + 3 Futures price points
        before triggering the main dashboard analytics callback.
        """
        token = data.get("tk")
        ltp = float(data.get("lp", 0.0))
        
        if not token or ltp <= 0.0 or token not in self.token_map:
            return
            
        mapping = self.token_map[token]
        symbol = mapping["symbol"]
        contract_type = mapping["type"]
        
        if symbol not in self._price_buffer:
            self._price_buffer[symbol] = {"spot": 0.0, "current": 0.0, "next": 0.0, "far": 0.0}
            
        self._price_buffer[symbol][contract_type] = ltp
        
        # Fire callback once all 4 prices have initialized, or immediately for INDIAVIX (spot only)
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
                        prices["far"]
                    )
                except Exception as e:
                    logger.error(f"Tick callback error for {symbol}: {e}")

    async def _resolve_shoonya_tokens(self, symbol: str) -> Dict[str, dict]:
        """
        Resolves a symbol to its respective Shoonya NSE Spot Token and NFO Futures Tokens.
        Queries the daily database instrument table synced from Shoonya.
        """
        from app.db.session import AsyncSessionLocal
        from app.db.models import Company, LotSize
        from sqlalchemy import select
        
        resolved = {}
        try:
            async with AsyncSessionLocal() as db:
                # Query spot token
                stmt_company = select(Company).where(Company.symbol == symbol, Company.is_active == True)
                res_company = await db.execute(stmt_company)
                company = res_company.scalar_one_or_none()
                if company and company.spot_token:
                    resolved[company.spot_token] = {
                        "symbol": symbol,
                        "type": "spot",
                        "exchange": company.exchange
                    }
                
                # Query futures tokens sorted by expiry month (Near, Next, Far)
                stmt_lots = select(LotSize).where(LotSize.symbol == symbol).order_by(LotSize.expiry_month.asc())
                res_lots = await db.execute(stmt_lots)
                futures = res_lots.scalars().all()
                
                types = ["current", "next", "far"]
                for idx, fut in enumerate(futures[:3]):
                    if fut.token:
                        if symbol == "INDIAVIX":
                            continue
                        resolved[fut.token] = {
                            "symbol": symbol,
                            "type": types[idx],
                            "exchange": "NFO"
                        }
        except Exception as e:
            logger.error(f"Failed resolving Shoonya tokens from DB for {symbol}: {e}")
            
        return resolved
